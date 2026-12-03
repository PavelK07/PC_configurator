import ast
import itertools
import logging
import re
import sqlite3
import time
from functools import lru_cache


# ---------------------------------------------------------------------
# Логирование
# ---------------------------------------------------------------------

def setup_logger(log_file="pc_builder.log", log_level="INFO", console=True):
    """
    Настраивает логирование в файл и, при необходимости, в консоль.

    Уровни:
      INFO  — основные этапы и результаты;
      DEBUG — подробности проверок совместимости и причины отказов.
    """
    logger = logging.getLogger("pc_builder")
    logger.setLevel(getattr(logging, str(log_level).upper(), logging.INFO))
    logger.propagate = False

    # Удаляем старые обработчики, чтобы при повторных вызовах
    # сообщения не дублировались.
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    if log_file:
        file_handler = logging.FileHandler(
            log_file,
            mode="w",
            encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    if console:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

    return logger


# ---------------------------------------------------------------------
# Общие вспомогательные функции
# ---------------------------------------------------------------------

def db_connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    return cursor, conn

def get_table(cursor, table_name):
    """Возвращает таблицу SQLite в виде списка словарей."""
    cursor.execute(f"SELECT * FROM {table_name}")
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def num(item, field, default=0):
    """Числовое поле с безопасной обработкой NULL."""
    result = item.get(field)
    return default if result is None else result


@lru_cache(maxsize=8192)
def norm(value):
    return str(value or "").strip().lower()


@lru_cache(maxsize=4096)
def split_tokens(value):
    """Разбивает строку со значениями; результат кэшируется для повторных проверок."""
    return tuple(
        token.strip()
        for token in re.split(r"[,;/\s]+", str(value or "").strip())
        if token.strip()
    )


@lru_cache(maxsize=2048)
def extract_ints(value):
    """Извлекает числа из строки (например, размеров СЖО)."""
    return frozenset(int(x) for x in re.findall(r"\d+", str(value or "")))

def parse_literal(value):
    """Преобразует строковое представление списка в Python-объект."""
    if value is None:
        return None
    if isinstance(value, (list, tuple, int, float)):
        return value
    try:
        return ast.literal_eval(str(value))
    except (ValueError, SyntaxError):
        return value


# ---------------------------------------------------------------------
# Проверка кабелей и разъёмов блока питания
# ---------------------------------------------------------------------

def cable_supports(cable, required_pin_count):
    """
    Проверяет, может ли один кабель питать разъём заданного типа.

    Примеры:
      [6, 2] поддерживает 8 pin;
      [4, 4] поддерживает 8 pin и 4 pin;
      [16] поддерживает 16 pin.
    """
    if isinstance(cable, (list, tuple)):
        values = []
        for value in cable:
            try:
                values.append(int(value))
            except (TypeError, ValueError):
                continue

        return (
            sum(values) == required_pin_count
            or required_pin_count in values
        )

    try:
        return int(cable) == required_pin_count
    except (TypeError, ValueError):
        return False


def as_cable_list(specification):
    """
    Приводит описание кабелей к списку отдельных кабелей.

    Например:
      '[[6,2],[6,2]]' -> [[6, 2], [6, 2]]
      '[20,4]'        -> [[20, 4]]
      '24'            -> [24]
    """
    parsed = parse_literal(specification)

    if parsed is None:
        return []

    if not isinstance(parsed, (list, tuple)):
        return [parsed]

    parsed = list(parsed)

    if not parsed:
        return []

    # Плоский список [20, 4] означает один кабель 20+4.
    if all(not isinstance(x, (list, tuple)) for x in parsed):
        return [parsed]

    # Вложенный список означает несколько отдельных кабелей.
    return parsed


def match_cables(specification, requirements):
    """
    Проверяет, хватает ли отдельных кабелей под все требования.
    Один кабель нельзя использовать дважды.

    requirements — список требований, например [8, 8] или [16, 8].
    """
    cables = as_cable_list(specification)
    used = set()

    for required in requirements:
        found_index = None

        for index, cable in enumerate(cables):
            if index in used:
                continue

            if cable_supports(cable, required):
                found_index = index
                break

        if found_index is None:
            return False

        used.add(found_index)

    return True


def motherboard_cpu_requirements(cpu_connector):
    """
    '8+4' -> [8, 4]
    '8'   -> [8]
    Пустое значение означает отсутствие дополнительного требования.
    """
    if cpu_connector is None:
        return []

    values = []
    for part in str(cpu_connector).split("+"):
        part = part.strip()
        if part.isdigit():
            values.append(int(part))

    return values


def psu_matches_motherboard(psu, motherboard):
    # Основной ATX-разъём материнской платы, обычно 24 pin.
    main_required = num(motherboard, "main_power_connector", 24)

    if main_required:
        if not match_cables(
            psu.get("main_power_connector"),
            [int(main_required)]
        ):
            return False

    # Дополнительное питание процессора: например, 8+4 pin.
    cpu_required = motherboard_cpu_requirements(
        motherboard.get("cpu_power_connector")
    )

    if cpu_required and not match_cables(
        psu.get("cpu_power_connector"),
        cpu_required
    ):
        return False

    return True


def psu_matches_gpu(psu, gpu):
    if gpu is None:
        return True

    connector_type = num(gpu, "additional_power_connectors_type", 0)
    connector_count = num(gpu, "additional_power_connectors_count", 0)

    if connector_count <= 0:
        return True

    if not connector_type:
        # Если количество разъёмов указано, а тип неизвестен,
        # нельзя достоверно подтвердить совместимость.
        return False

    return match_cables(
        psu.get("gpu_power_connector"),
        [int(connector_type)] * int(connector_count)
    )


# ---------------------------------------------------------------------
# Совместимость CPU, GPU, RAM и материнской платы
# ---------------------------------------------------------------------

def cpu_matches_motherboard(cpu, motherboard):
    if norm(cpu.get("socket")) not in norm(motherboard.get("socket")):
        return False

    if num(cpu, "mem_type", -1) != num(motherboard, "mem_type", -2):
        return False

    return True


def gpu_matches_motherboard(gpu, motherboard):
    if gpu is None:
        return True
        
    slots = motherboard.get("pci_e_slots_count")
    return slots is None or slots >= 1


def get_ram_candidates(rams, cpu, motherboard, limit):
    result = []

    cpu_max = num(cpu, "max_mem", None)
    board_max = num(motherboard, "max_mem", None)

    max_memory_values = [
        x for x in (cpu_max, board_max)
        if x is not None and x > 0
    ]
    max_memory = min(max_memory_values) if max_memory_values else float("inf")

    for ram in rams:
        if num(ram, "mem_type", -1) != num(cpu, "mem_type", -2):
            continue

        if num(ram, "mem_type", -1) != num(motherboard, "mem_type", -2):
            continue

        if num(ram, "module_count", 0) > num(motherboard, "mem_slots", 0):
            continue

        if num(ram, "total_capacity", 0) > max_memory:
            continue

        result.append(ram)

    # Эвристика: больший объём и частота предпочтительнее,
    # цена используется как дополнительный критерий.
    result.sort(
        key=lambda x: (
            num(x, "total_capacity"),
            num(x, "frequency"),
            -num(x, "price", 10**12)
        ),
        reverse=True
    )

    return result[:limit]


# ---------------------------------------------------------------------
# Накопители
# ---------------------------------------------------------------------

def capacities_match(actual_capacity, required_capacity):
    """Сопоставляет объёмы с учётом распространённых эквивалентов."""
    try:
        actual = int(actual_capacity)
        required = int(required_capacity)
    except (TypeError, ValueError):
        return False

    equivalent_groups = ({120,128}, {240, 256}, {500, 512}, {1000,1024})
    if actual == required:
        return True
    return any(actual in group and required in group for group in equivalent_groups)


def get_drive_candidates(drives, count, required_sizes=None):
    """
    Возвращает список накопителей: по одному на каждый требуемый объём.
    При отсутствии required_sizes выбирает count самых дешёвых.
    """
    if count == 0:
        return []

    if required_sizes is not None:
        if len(required_sizes) != count:
            raise ValueError(
                f"Количество размеров ({len(required_sizes)}) "
                f"должно совпадать с количеством накопителей ({count})."
            )

        available = list(drives)
        selected = []
        for required_size in required_sizes:
            matching = [
                drive for drive in available
                if capacities_match(drive.get("capacity"), required_size)
            ]
            if not matching:
                return None  # кидать ошибку про неправильный объем, или брать ближайший объем
            matching.sort(key=lambda x: num(x, "price", 10**12))
            chosen = matching[0]
            selected.append(chosen)
            available.remove(chosen)
        return selected

    if len(drives) < count:
        return None

    ordered = sorted(drives, key=lambda x: num(x, "price", 10**12))
    return ordered[:count]


def nvme_fits_motherboard(ssd, motherboard):
    """Проверяет форм-фактор M.2 и совместимость версии PCIe."""
    supported = motherboard.get("nvme_form_factors_support")
    drive_form = re.sub(r"\D", "", str(ssd.get("form_factor") or ""))

    if not supported or not drive_form:
        return False

    supported_forms = re.findall(r"\d{4,5}", str(supported))
    if drive_form not in supported_forms:
        return False

    drive_pcie = num(ssd, "pci_e_version", 0)
    board_pcie = num(motherboard, "main_nvme_slot_pci_e_version", 0)

    # PCIe обратно совместим: накопитель старшей платы не ограничивает
    # работу более старого SSD, но SSD новее контроллера платы не подходит.
    return bool(drive_pcie and board_pcie and drive_pcie <= board_pcie)


def drives_fit_case(sata_drives, hdd_drives, case):
    """Проверяет отсеки корпуса для SATA SSD и HDD."""
    count_25 = 0
    count_35 = 0

    for drive in list(sata_drives) + list(hdd_drives):
        form = norm(drive.get("form_factor"))
        if "2.5" in form or "2,5" in form:
            count_25 += 1
        elif "3.5" in form or "3,5" in form:
            count_35 += 1
        else:
            return False

    slots_25 = case.get("disk_2_5_slot_count")
    slots_35 = case.get("disk_3_5_slot_count")
    if slots_25 is not None and count_25 > slots_25:
        return False
    if slots_35 is not None and count_35 > slots_35:
        return False
    return True


# ---------------------------------------------------------------------
# Кулер и корпус
# ---------------------------------------------------------------------

def cooler_supports_cpu(cooler, cpu):
    """
    Проверяет сокет CPU по списку сокетов кулера.

    Важно: split_tokens() здесь использовать нельзя, потому что он
    разбивает строки по пробелам и превращает "LGA 1700" в два токена.
    """
    cpu_socket = re.sub(r"\\s+", "", norm(cpu.get("socket")))

    cooler_sockets = {
        re.sub(r"\\s+", "", norm(token))
        for token in re.split(r"[,;/]+", str(cooler.get("sockets") or ""))
        if token.strip()
    }

    return bool(cpu_socket and cpu_socket in cooler_sockets)


def case_fits_dimensions(case, max_dimensions):
    if not max_dimensions:
        return True

    for dimension in ("height", "width", "depth"):
        maximum = max_dimensions.get(dimension)

        if maximum is not None:
            actual = case.get(dimension)

            if actual is None or actual > maximum:
                return False

    return True


def case_supports_motherboard(case, motherboard):
    supported = {
        norm(token)
        for token in split_tokens(case.get("mother_board_form_factor"))
    }

    board_form = norm(motherboard.get("form_factor"))

    # Если данные о поддержке отсутствуют, не подтверждаем совместимость.
    return bool(board_form and board_form in supported)


def case_supports_psu(case, psu):
    case_support = norm(case.get("power_block_form_factor"))
    psu_form = norm(psu.get("form_factor"))
    

    if not case_support or not psu_form:
        return False

    supported = {
        norm(token)
        for token in split_tokens(case_support)
    }
    # print('\n\n',case.get("name"),case_support, psu_form,supported, psu_form in supported, '\n\n')
    return psu_form in supported


def case_supports_cooler(case, cooler):
    if not num(cooler, "is_liquid_cooling_system", 0):
        max_height = case.get("max_cpu_cooler_height")
        cooler_height = cooler.get("height")

        if max_height is None or cooler_height is None:
            return False

        return cooler_height <= max_height

    # Для СЖО проверяем номинальный размер радиатора:
    # количество вентиляторов * размер вентилятора.
    fan_count = num(cooler, "fan_count", 0)
    fan_size = num(cooler, "fan_size", 0)

    if fan_count > 0 and fan_size > 0:
        radiator_size = fan_count * fan_size
    else:
        radiator_size = num(cooler, "radiator_length", 0)

    if not radiator_size:
        return False

    supported_sizes = extract_ints(case.get("lcs_sizes"))

    return radiator_size in supported_sizes


def case_supports_gpu(case, gpu):
    if gpu is None:
        return True

    max_length = case.get("max_gpu_length")
    gpu_length = gpu.get("length")

    if max_length is None or gpu_length is None:
        return False
    return gpu_length <= max_length


def color_matches(case_color, desired_color):
    if not desired_color:
        return True

    case_color = norm(case_color)
    desired_color = norm(desired_color)

    if not case_color:
        return False

    return (
        case_color == desired_color
        or desired_color in case_color
        or case_color in desired_color
    )


# ---------------------------------------------------------------------
# Блок питания
# ---------------------------------------------------------------------

def get_psu_candidates(psus, cpu, gpu, sata_count, hdd_count, motherboard, budget=None, start_psu_prise=0):
    cpu_tdp = num(cpu, "tdp", 0)
    gpu_tdp = num(gpu, "tdp", 0) if gpu else 0

    recommended = num(gpu, "recommended_power_block_power", 0) if gpu else 0

    # Приближённая оценка требуемой мощности с запасом.
    calculated = int((cpu_tdp + gpu_tdp) * 1.25 + 100)
    required_power = max(recommended, calculated)

    result = []

    # В сборках от 100 000 руб. задаём минимальный ценовой уровень БП.
    minimum_price = max(0, start_psu_prise or 0)
    if budget is not None and budget >= 100000:
        minimum_price = max(minimum_price, 7000 + 0.022 * budget)

    for psu in psus:
        if num(psu, "price", 0) < minimum_price:
            continue

        if num(psu, "power", 0) < required_power:
            continue

        if num(psu, "sata_power_connector_count", 0) < (sata_count + hdd_count):
            continue

        if not psu_matches_motherboard(psu, motherboard):
            continue

        if not psu_matches_gpu(psu, gpu):
            continue

        result.append(psu)

    result.sort(key=lambda x: num(x, "price", 10**12))
    return result


# ---------------------------------------------------------------------
# Оценка сборки
# ---------------------------------------------------------------------

def component_performance(component):
    if component is None:
        return 0.0

    try:
        return float(component.get("performance") or 0)
    except (TypeError, ValueError):
        return 0.0


def calculate_score(cpu, gpu, total_price, budget, max_cpu_perf, max_gpu_perf):
    cpu_score = (
        component_performance(cpu) / max_cpu_perf
        if max_cpu_perf > 0 else 0
    )

    if gpu is None:
        performance_score = cpu_score
    else:
        gpu_score = (
            component_performance(gpu) / max_gpu_perf
            if max_gpu_perf > 0 else 0
        )

        # Игровой профиль: приоритет видеокарте.
        performance_score = gpu_score * 0.70 + cpu_score * 0.30

    # Небольшой бонус за эффективное использование бюджета.
    budget_usage = total_price / budget if budget else 0
    return performance_score * (0.90 + 0.10 * budget_usage)


# ---------------------------------------------------------------------
# Основная функция
# ---------------------------------------------------------------------

def build_pc(
    db_conn,
    budget,                         # число
    candidate_limit=7,              # число - лимит кандидатов для отбора, чем больше тем дольше работает программа
    need_gpu=True,                  # True/False
    max_case_dimensions=None,       # {"height": 500, "width": 250, "depth": 500} Все размеры в миллиметрах.
    desired_case_color=None,        # "черный"/"белый"
    cpu_brand=None,                 # "AMD"/"INTEL"
    sata_count=0,                   # число
    nvme_count=0,                   # число
    hdd_count=0,                    # число
    sata_sizes=None,                # [256]/[512,1024] - внутри числа это объемы дисков, возможные значения: от 128 до 8192 как в бд 
    nvme_sizes=None,                # [256]/[512,1024] - внутри числа это объемы дисков, возможные значения: от 128 до 4096 как в бд ,  
    hdd_sizes=None,                 # [1024]/[4096,8192] - внутри числа это объемы дисков, возможные значения: от 1024 до 32768 как в бд 
    desired_ram_capacity=None,      # число
    desired_ram_module_count=None,  # число
    desired_ram_tipe=None,          # число
    desired_cpu_cores=None,         # число
    needed_cpu_cores=None,          # число
    desired_vram_capacity=None,     # число
    start_psu_prise=0               # число
):
    """
    Подбирает совместимую сборку ПК.

    sata_count, nvme_count, hdd_count:
        Количество накопителей каждого типа.

    desired_ram_capacity:
        Желаемый общий объём оперативной памяти в ГБ (поле total_capacity).
    desired_ram_module_count:
        Желаемое количество модулей оперативной памяти.
    desired_ram_tipe:
        Желаемый тип памяти (сравнивается с полем mem_type) после количества модулей.
    desired_cpu_cores:
        Желаемое количество ядер CPU; если совпадений среди кандидатов нет,
        пожелание игнорируется.
    needed_cpu_cores:
        Необходимое количество ядер CPU. Если процессоры с таким числом ядер
        не проходят по ценовому лимиту, выбирается лучший по производительности
        из трёх самых дешёвых процессоров с нужным количеством ядер.
    desired_vram_capacity:
        Желаемый объём видеопамяти GPU. Если точного совпадения среди
        прошедших ценовое ограничение карт нет, выбираются все карты
        с максимальным доступным объёмом VRAM. Затем применяется candidate_limit.
    start_psu_prise:
        Нижняя граница цены БП. Для бюджета от 100 000 руб. применяется
        максимум из этого значения и 7000 + 2,2% бюджета.

    sata_sizes, nvme_sizes, hdd_sizes:
        Списки требуемых объёмов в ГБ, например [512, 1024].
        Если None, выбираются самые дешёвые накопители нужного количества.
        240 и 256 ГБ считаются эквивалентными; 500 и 512 ГБ — тоже.

    max_case_dimensions:
        {"height": 500, "width": 250, "depth": 500}
        Все размеры задаются в миллиметрах.

    need_gpu:
        True  — нужна дискретная видеокарта.
        False — дискретная видеокарта не нужна, CPU должен иметь iGPU.

    desired_case_color:
        Желаемый цвет корпуса. Совпадение является предпочтением,
        а не обязательным условием.

    candidate_limit:
        Максимальное количество кандидатов на этапе предварительного отбора.

    Ограничения бюджета:
        CPU — 7% бюджета при need_gpu=True и 14% при need_gpu=False;
        GPU — прежнее ограничение 40% бюджета;
        RAM подбирается после остальных компонентов по оставшемуся бюджету.
        Цена БП не ниже start_psu_prise; при бюджете от 100 000 руб.
        применяется максимум из start_psu_prise и 7 000 + 2,2% бюджета.
        Если сборка в бюджет не помещается, возвращается самая дешёвая
        совместимая сборка среди рассмотренных кандидатов.

    log_file:
        Путь к файлу логов. Если None — запись в файл отключена.

    log_level:
        "INFO" — основные этапы; "DEBUG" — подробные проверки.

    log_to_console:
        Выводить ли сообщения одновременно в консоль.
    """
    log_file="pc_builder.log"
    log_level="INFO"        # DEBUG включать только для поиска причин несовместимости
    log_to_console=False

    logger = setup_logger(log_file, log_level, log_to_console)
    logger.info("=" * 75)
    logger.info("Начало подбора сборки")
    logger.info(
        "Параметры: бюджет=%s, SATA=%s %s, NVMe=%s %s, HDD=%s %s, "
        "нужна GPU=%s, макс. размеры корпуса=%s, цвет=%s, лимит=%s, "
        "желаемая RAM=%s ГБ/%s модулей/тип=%s, "
        "CPU: желаемые ядра=%s, необходимые ядра=%s, VRAM=%s, стартовая цена БП=%s",
        budget, sata_count, sata_sizes, nvme_count, nvme_sizes,
        hdd_count, hdd_sizes, need_gpu,
        max_case_dimensions, desired_case_color, candidate_limit,
        desired_ram_capacity, desired_ram_module_count, desired_ram_tipe,
        desired_cpu_cores, needed_cpu_cores, desired_vram_capacity, start_psu_prise
    )

    if budget <= 0:
        raise ValueError("Бюджет должен быть больше нуля.")

    if sata_count < 0 or nvme_count < 0 or hdd_count < 0:
        raise ValueError("Количество накопителей не может быть отрицательным.")

    for label, count, sizes in (
        ("SATA SSD", sata_count, sata_sizes),
        ("NVMe SSD", nvme_count, nvme_sizes),
        ("HDD", hdd_count, hdd_sizes),
    ):
        if sizes is not None and len(sizes) != count:
            raise ValueError(
                f"Для {label}: количество размеров ({len(sizes)}) "
                f"должно совпадать с количеством накопителей ({count})."
            )

    if candidate_limit < 1:
        raise ValueError("candidate_limit должен быть не меньше 1.")

    logger.info("Загрузка комплектующих из БД")

    # conn = sqlite3.connect(db_path)
    # conn.row_factory = sqlite3.Row

    try:
        cursor = db_conn.cursor()

        # Названия таблиц соответствуют обновлённой схеме.
        table_names = (
            "cpu",
            "gpu",
            "ram",
            "mother_boards",
            "ssd_sata",
            "ssd_nvme",
            "hdd",
            "power_blocks",
            "cpu_coolers",
            "cases"
        )
        data = {}

        for table in table_names:
            data[table] = get_table(cursor, table)
            logger.info("Загружено из %-15s: %d записей", table, len(data[table]))

    except Exception:
        logger.exception("Ошибка при загрузке таблиц из базы данных")
        raise
    finally:
        db_conn.close()

    cpus_before = len(data["cpu"])
    cpu_budget_share = 0.14 if not need_gpu else 0.07

    if cpu_brand: 
        cpu_pool = [
            cpu for cpu in list(data["cpu"])
            if norm(cpu.get("brand")) == norm(cpu_brand)
        ]
    else:
        cpu_pool = list(data["cpu"])
    
    if not need_gpu:
        cpu_pool = [
            cpu for cpu in cpu_pool
            if bool(num(cpu, "integrated_graphics", 0))
        ]

    if needed_cpu_cores is not None:
        required_core_cpus = [
            cpu for cpu in cpu_pool
            if cpu["cores"] == needed_cpu_cores
        ]
        required_core_cpus.sort(key=lambda x: num(x, "price", 10**12))

        if not required_core_cpus:
            required_core_cpus = [
                cpu for cpu in cpu_pool
                if cpu["cores"] >= needed_cpu_cores
            ]
            required_core_cpus.sort(key=lambda x: (-x["cores"], x["price"]))

            logger.warning(
                "Не найдено процессоров с необходимым количеством ядер: %s. Ищем с бОльшим",
                needed_cpu_cores
            )

        affordable_required_cpus = [
            cpu for cpu in required_core_cpus
            if num(cpu, "price", 10**12) < budget * cpu_budget_share
        ]
        if affordable_required_cpus:
            cpus = affordable_required_cpus
        else:
            seen = set()
            cheapest_three = []
            for cpu in required_core_cpus:
                if cpu["cores"] not in seen:
                    seen.add(cpu["cores"])
                    cheapest_three.append(cpu)
                    if len(cheapest_three) == 3:
                        break
            cheapest_three = required_core_cpus[:3]
            cpus = [max(cheapest_three, key=component_performance)]
            logger.warning(
                "CPU с %s ядрами не проходят ценовой лимит %.0f%% бюджета. "
                "Выбран лучший по производительности из трёх самых дешёвых.",
                needed_cpu_cores, cpu_budget_share * 100
            )
    else:
        cpus = [
            cpu for cpu in cpu_pool
            if num(cpu, "price", 10**12) < budget * cpu_budget_share
        ]

    logger.info(
        "Ограничение цены CPU: %.0f%% бюджета (%.2f); кандидатов: %d из %d",
        cpu_budget_share * 100, budget * cpu_budget_share, len(cpus), cpus_before
    )

    if desired_cpu_cores is not None:
        desired_core_cpus = [
            cpu for cpu in cpus
            if cpu["cores"] >= desired_cpu_cores
        ]
        if desired_core_cpus:
            cpus = desired_core_cpus
        else:
            logger.info(
                "CPU с желаемыми %s ядрами не проходят по ограничениям; "
                "пожелание будет проигнорировано.",
                desired_cpu_cores
            )

    cpus.sort(key=component_performance, reverse=True)
    cpus = cpus[:candidate_limit]
    logger.info(
        "CPU в shortlist: %s",
        [f"{x['name']} ({x['price']})" for x in cpus]
    )

    if need_gpu:
        gpus_before = len(data["gpu"])
        gpus = [
            x for x in data["gpu"]
            if num(x, "price", 10**12) < (budget * 0.5)
        ]
        logger.info(
            "GPU после ограничения по цене: %d из %d",
            len(gpus), gpus_before
        )
        if desired_vram_capacity is not None and gpus:
            matching_vram = [
                gpu for gpu in gpus
                if num(gpu, "video_mem_capacity", -1) == desired_vram_capacity
            ]

            if matching_vram:
                gpus = matching_vram
                logger.info(
                    "Найдены видеокарты с желаемым объёмом VRAM %s ГБ: %d",
                    desired_vram_capacity, len(gpus)
                )
            else:
                # Точного совпадения нет: выбираем все карты с наибольшим доступным VRAM.
                max_available_vram = max(
                    num(gpu, "video_mem_capacity", -1)
                    for gpu in gpus
                )
                gpus = [
                    gpu for gpu in gpus
                    if num(gpu, "video_mem_capacity", -1) == max_available_vram
                ]
                logger.info(
                    "Видеокарт с желаемым VRAM %s ГБ в бюджете нет. "
                    "Максимальный доступный объём: %s ГБ; "
                    "кандидатов с таким объёмом: %d",
                    desired_vram_capacity, max_available_vram, len(gpus)
                )

        # Лимит применяется только после отбора по VRAM, чтобы карты
        # с меньшим объёмом видеопамяти не вытесняли более подходящие.
        gpus.sort(key=component_performance, reverse=True)
        gpus = gpus[:candidate_limit]
        logger.info(
            "GPU в shortlist: %s",
            [f"{x['name']} ({x['price']})" for x in gpus]
        )
    else:
        gpus = [None]
        logger.info("Дискретная видеокарта не требуется")

    if not cpus or not gpus:
        logger.warning(
            "Нет подходящих CPU или GPU. Подбор завершён без результата."
        )
        return None # Нет подходящих под параметры cpu или gpu 

    max_cpu_perf = max(component_performance(x) for x in cpus)
    max_gpu_perf = (
        max(component_performance(x) for x in gpus if x is not None)
        if need_gpu else 0
    )

    # SATA SSD и HDD подбираются по требуемым объёмам один раз.
    # NVMe подбираются отдельно для каждой материнской платы,
    # поскольку важны её форм-фактор M.2 и версия PCIe.
    sata_drives = get_drive_candidates(
        data["ssd_sata"], sata_count, sata_sizes
    )
    hdd_drives = get_drive_candidates(
        data["hdd"], hdd_count, hdd_sizes
    )

    if sata_drives is None:
        logger.warning(
            "Не удалось подобрать SATA SSD: требуется %d, доступно %d, размеры=%s",
            sata_count, len(data["ssd_sata"]), sata_sizes
        )
        return None # перепроверить корректность объемов

    if hdd_drives is None:
        logger.warning(
            "Не удалось подобрать HDD: требуется %d, доступно %d, размеры=%s",
            hdd_count, len(data["hdd"]), hdd_sizes
        )
        return None # перепроверить корректность объемов

    logger.info(
        "Подобраны SATA SSD=%d и HDD=%d; NVMe будут подбираться для каждой платы",
        len(sata_drives), len(hdd_drives)
    )

    # Два результата за один проход:
    # 1) лучшая сборка в бюджете по текущей системе оценки;
    # 2) самая дешёвая совместимая сборка среди рассмотренных вариантов.
    best_build = None
    best_score = -1
    cheapest_build = None

    stats = {
        "cpu_gpu_pairs": 0,
        "motherboards_checked": 0,
        "motherboards_rejected_cpu": 0,
        "motherboards_rejected_gpu": 0,
        "motherboards_rejected_sata": 0,
        "motherboards_rejected_nvme": 0,
        "motherboards_compatible": 0,
        "no_ram": 0,
        "no_cooler": 0,
        "no_psu": 0,
        "no_nvme": 0,
        "case_checks": 0,
        "case_rejected_dimensions": 0,
        "case_rejected_motherboard": 0,
        "case_rejected_psu": 0,
        "case_rejected_gpu": 0,
        "case_rejected_cooler": 0,
        "case_rejected_drives": 0,
        "case_candidates": 0,
        "cpu_plus_gpu_over_budget": 0,
        "over_budget": 0,
        "builds_evaluated": 0,
        "best_build_updates": 0
    }

    logger.info(
        "Начинаем перебор: CPU=%d, GPU=%d, материнских плат=%d",
        len(cpus), len(gpus), len(data["mother_boards"])
    )

    # Ограничиваем число вариантов второстепенных комплектующих.
    ram_limit = min(candidate_limit, 5)
    cooler_limit = min(candidate_limit, 4)
    psu_limit = min(candidate_limit, 5)
    case_limit = min(candidate_limit, 8)

    # Сортировка корпусов выполняется один раз. Далее можно остановить
    # проверку после первых case_limit совместимых корпусов: это эквивалентно
    # прежнему полному перебору, сортировке и срезу, но без лишних проверок.
    ordered_cases = sorted(
        data["cases"],
        key=lambda case: (
            not color_matches(case.get("color"), desired_case_color),
            num(case, "price", 10**12)
        )
    )

    for cpu in cpus:
        logger.info("Рассматриваем CPU: %s, цена=%s", cpu["name"], cpu["price"])

        for gpu in gpus:
            stats["cpu_gpu_pairs"] += 1
            gpu_label = gpu["name"] if gpu else "без дискретной GPU"
            logger.info("  Пара CPU + GPU: %s + %s", cpu["name"], gpu_label)

            base_price = num(cpu, "price") + (
                num(gpu, "price") if gpu else 0
            )

            if base_price >= budget:
                stats["cpu_plus_gpu_over_budget"] += 1
                logger.debug(
                    "  Пара CPU/GPU отклонена по бюджету: %s > %s",
                    base_price, budget
                )
                continue

            # Для каждой пары CPU + GPU сначала отбираем платы,
            # совместимые с CPU по сокету и типу памяти. Только после
            # этого ограничиваем список candidate_limit кандидатами.
            compatible_cpu_motherboards = [
                motherboard
                for motherboard in data["mother_boards"]
                if cpu_matches_motherboard(cpu, motherboard)
            ]
            compatible_cpu_motherboards.sort(
                key=lambda x: num(x, "price", 10**12)
            )
            motherboard_candidates = compatible_cpu_motherboards[:candidate_limit]

            logger.info(
                "  Материнские платы для пары CPU/GPU: "
                "%d совместимых по CPU из %d; после лимита: %d",
                len(compatible_cpu_motherboards),
                len(data["mother_boards"]),
                len(motherboard_candidates)
            )
            logger.debug(
                "  Кандидаты MB: %s",
                [
                    f"{x['name']} ({num(x, 'price')})"
                    for x in motherboard_candidates
                ]
            )
            
            for motherboard in motherboard_candidates:
                stats["motherboards_checked"] += 1

                if not gpu_matches_motherboard(gpu, motherboard):
                    stats["motherboards_rejected_gpu"] += 1
                    logger.debug(
                        " '%s' отклонена: "
                        "нет подходящего PCIe-слота",
                        motherboard["name"]
                    )
                    continue
                
                if num(motherboard, "sata_ports_count", 0) < (sata_count + hdd_count):
                    stats["motherboards_rejected_sata"] += 1
                    logger.debug(
                        " '%s' отклонена: "
                        "нужно SATA-портов=%d (SSD + HDD), доступно=%d",
                        motherboard["name"], sata_count + hdd_count,
                        num(motherboard, "sata_ports_count", 0)
                    )
                    continue

                if num(motherboard, "nvme_slots_count", 0) < nvme_count:
                    stats["motherboards_rejected_nvme"] += 1
                    logger.debug(
                        " '%s' отклонена: "
                        "нужно NVMe-слотов=%d, доступно=%d",
                        motherboard["name"], nvme_count,
                        num(motherboard, "nvme_slots_count", 0)
                    )
                    continue

                stats["motherboards_compatible"] += 1
                logger.debug(
                    "    Материнская плата прошла базовые проверки: %s",
                    motherboard["name"]
                )
                
                if not num(motherboard, "main_pci_e_slot_version", 0) and gpu:
                    # Отсутствие версии PCIe не доказывает отсутствие слота,
                    # поэтому не отбрасываем плату только по этому полю.
                    pass

                compatible_rams = get_ram_candidates(
                    data["ram"], cpu, motherboard, len(data["ram"])
                )
                if not compatible_rams:
                    stats["no_ram"] += 1
                    logger.debug(
                        "    Для платы '%s' не найдена совместимая RAM",
                        motherboard["name"]
                    )
                    continue
                
                # Отдельный заранее отсортированный список нужен для случая,
                # когда ни один комплект не помещается в остаток бюджета.
                compatible_rams_by_price = sorted(
                    compatible_rams,
                    key=lambda item: num(item, "price", 10**12)
                )

                logger.debug(
                    "    Совместимых комплектов RAM до учёта остатка бюджета: %d",
                    len(compatible_rams)
                )

                possible_coolers = [
                    cooler for cooler in data["cpu_coolers"]
                    if cooler_supports_cpu(cooler, cpu)
                    and num(cooler, "heat_dissipation", 0)
                    >= num(cpu, "tdp", 0) * 1.20
                ]

                possible_coolers.sort(
                    key=lambda x: num(x, "price", 10**12)
                )
                possible_coolers = possible_coolers[:cooler_limit]
                
                if not possible_coolers:
                    stats["no_cooler"] += 1
                    logger.debug(
                        "    Для CPU '%s' не найден совместимый кулер "
                        "(сокет/теплоотвод)",
                        cpu["name"]
                    )
                    continue
                logger.debug("    Подходящих кулеров: %d", len(possible_coolers))
                
                possible_psus = get_psu_candidates(
                    data["power_blocks"],
                    cpu,
                    gpu,
                    sata_count,
                    hdd_count,
                    motherboard,
                    budget,
                    start_psu_prise
                )[:psu_limit]

                if not possible_psus:
                    stats["no_psu"] += 1
                    logger.debug(
                        "    Не найден БП для CPU='%s', GPU='%s', платы='%s'. "
                        "Проверялись мощность, SATA-питание и кабели CPU/GPU/ATX",
                        cpu["name"], gpu_label, motherboard["name"]
                    )
                    continue
                if budget >= 100000:
                    logger.debug(
                        "    Для БП действует минимальная цена: %.2f руб.",
                        max(start_psu_prise or 0, 7000 + 0.022 * budget)
                    )
                logger.debug("    Подходящих блоков питания: %d", len(possible_psus))

                # Для каждой платы подбираем NVMe по M.2, версии PCIe и объёму.
                compatible_nvme = [
                    ssd for ssd in data["ssd_nvme"]
                    if nvme_fits_motherboard(ssd, motherboard)
                ]
                nvme_drives = get_drive_candidates(
                    compatible_nvme, nvme_count, nvme_sizes
                )

                if nvme_drives is None:
                    stats["no_nvme"] += 1
                    logger.debug(
                        "    Для платы '%s' не найдено нужное количество NVMe: "
                        "размеры=%s, совместимых по M.2/PCIe=%d",
                        motherboard["name"], nvme_sizes, len(compatible_nvme)
                    )
                    continue

                logger.debug(
                    "    Подобраны накопители: SATA=%s, NVMe=%s, HDD=%s",
                    [x["name"] for x in sata_drives],
                    [x["name"] for x in nvme_drives],
                    [x["name"] for x in hdd_drives]
                )

                drives_price = (
                    sum(num(x, "price") for x in sata_drives)
                    + sum(num(x, "price") for x in nvme_drives)
                    + sum(num(x, "price") for x in hdd_drives)
                )
            
                for cooler, psu in itertools.product(
                    possible_coolers,
                    possible_psus
                ):
                    # Сначала учитываем все компоненты, кроме RAM.
                    # Оперативная память подбирается после корпуса,
                    # исходя из фактически оставшегося бюджета.
                    partial_price = (
                        base_price
                        + num(motherboard, "price")
                        + num(cooler, "price")
                        + num(psu, "price")
                        + drives_price
                    )

                    # Не прекращаем проверку, если промежуточная стоимость
                    # уже превышает бюджет: совместимую сборку всё равно
                    # нужно проверить и учесть как запасной результат.
                    
                    if partial_price >= budget:
                        logger.debug(
                            "    Набор без корпуса уже превышает бюджет: %s >= %s; "
                            "продолжаем проверку совместимости",
                            partial_price, budget
                        )

                    possible_cases = []
                    
                    for case in ordered_cases:
                        stats["case_checks"] += 1

                        if not case_fits_dimensions(
                            case, max_case_dimensions
                        ):
                            stats["case_rejected_dimensions"] += 1
                            logger.debug(
                                "      Корпус '%s' отклонён: "
                                "превышает заданные габариты",
                                case["name"]
                            )
                            continue

                        if not case_supports_motherboard(
                            case, motherboard
                        ):
                            stats["case_rejected_motherboard"] += 1
                            logger.debug(
                                "      Корпус '%s' отклонён: "
                                "не поддерживает форм-фактор платы '%s'",
                                case["name"], motherboard.get("form_factor")
                            )
                            continue

                        if not case_supports_psu(case, psu):
                            stats["case_rejected_psu"] += 1
                            logger.debug(
                                "      Корпус '%s' отклонён: "
                                "не поддерживает форм-фактор БП '%s'",
                                case["name"], psu.get("form_factor")
                            )
                            continue

                        if not case_supports_gpu(case, gpu):
                            stats["case_rejected_gpu"] += 1
                            logger.debug(
                                "      Корпус '%s' отклонён: "
                                "длина GPU не помещается",
                                case["name"]
                            )
                            continue

                        if not case_supports_cooler(case, cooler):
                            stats["case_rejected_cooler"] += 1
                            logger.debug(
                                "      Корпус '%s' отклонён: "
                                "кулер/радиатор не помещается",
                                case["name"]
                            )
                            continue

                        if not drives_fit_case(sata_drives, hdd_drives, case):
                            stats["case_rejected_drives"] += 1
                            logger.debug(
                                "      Корпус '%s' отклонён: "
                                "недостаточно отсеков для SATA-дисков",
                                case["name"]
                            )
                            continue
                        
                        possible_cases.append(case)
                        if len(possible_cases) >= case_limit:
                            break
                    
                    stats["case_candidates"] += len(possible_cases)

                    if possible_cases:
                        logger.debug(
                            "    Корпуса, прошедшие проверки: %s",
                            [x["name"] for x in possible_cases]
                        )
                    else:
                        logger.debug(
                            "    Не найден корпус для текущей комбинации"
                        )
                    for case in possible_cases:
                        price_without_ram = partial_price + num(case, "price")
                        remaining_for_ram = budget - price_without_ram

                        # RAM подбирается последней: сначала пробуем выполнить
                        # оба пожелания в пределах остатка бюджета.
                        affordable_rams = [
                            ram for ram in compatible_rams
                            if num(ram, "price", 10**12) <= remaining_for_ram
                        ]

                        preferred_rams = list(affordable_rams)
                        applied_ram_preferences = []

                        # Пожелания применяются последовательно в заданном порядке.
                        # Если по конкретному параметру совпадений нет, только
                        # это пожелание пропускается, остальные продолжают проверяться.
                        for preference_name, field_name, desired_value in (
                            ("объём", "total_capacity", desired_ram_capacity),
                            ("количество модулей", "module_count", desired_ram_module_count),
                            ("тип", "mem_type", desired_ram_tipe),
                        ):
                            if desired_value is None:
                                continue

                            matching = [
                                ram for ram in preferred_rams
                                if (
                                    str(ram[field_name]) == str(desired_value)
                                    if field_name == "mem_type"
                                    else ram[field_name] == desired_value
                                )
                            ]
                            if matching:
                                preferred_rams = matching
                                applied_ram_preferences.append(preference_name)
                            else:
                                logger.debug(
                                    "      Пожелание RAM по параметру '%s' "
                                    "не выполнено при остатке бюджета %s руб.; "
                                    "проверка продолжена без него.",
                                    preference_name, remaining_for_ram
                                )

                        if preferred_rams:
                            possible_rams = preferred_rams
                            ram_selection_mode = (
                                ", ".join(applied_ram_preferences)
                                if applied_ram_preferences else "только бюджет"
                            )
                        else:
                            # Даже самый дешёвый комплект не помещается:
                            # оставляем его для расчёта минимальной сборки.
                            possible_rams = compatible_rams_by_price[:ram_limit]
                            ram_selection_mode = "минимальная цена (выход за бюджет)"

                        possible_rams = possible_rams[:ram_limit]
                        if not possible_rams:
                            stats["no_ram"] += 1
                            logger.debug(
                                "      Не удалось подобрать RAM при остатке бюджета %s руб.",
                                remaining_for_ram
                            )
                            continue

                        logger.debug(
                            "      RAM при остатке %s руб.: стратегия='%s', кандидатов=%d",
                            remaining_for_ram, ram_selection_mode, len(possible_rams)
                        )

                        for ram in possible_rams:
                            total_price = (
                                partial_price
                                + num(case, "price")
                                + num(ram, "price")
                            )
                            stats["builds_evaluated"] += 1

                            score = calculate_score(
                                cpu,
                                gpu,
                                total_price,
                                budget,
                                max_cpu_perf,
                                max_gpu_perf
                            )

                            # Небольшое предпочтение корпусу нужного цвета.
                            if color_matches(
                                case.get("color"),
                                desired_case_color
                            ):
                                score *= 1.01

                            components = {
                                "cpu": cpu,
                                "gpu": gpu,
                                "motherboard": motherboard,
                                "ram": ram,
                                "cooler": cooler,
                                "power_supply": psu,
                                "case": case,
                                "sata_ssd": sata_drives,
                                "nvme_ssd": nvme_drives,
                                "hdd": hdd_drives
                            }

                            candidate_build = {
                                "components": components,
                                "total_price": total_price,
                                "remaining_budget": budget - total_price,
                                "score": score,
                                "within_budget": total_price <= budget
                            }

                            # Запоминаем самую дешёвую совместимую сборку,
                            # даже если она выходит за пределы бюджета.
                            if (
                                cheapest_build is None
                                or total_price < cheapest_build["total_price"]
                            ):
                                cheapest_build = candidate_build
                                logger.info(
                                    "Найдена более дешёвая совместимая сборка: "
                                    "%s руб. (бюджет: %s руб.)",
                                    total_price, budget
                                )

                            # Лучшую по оценке сборку выбираем только среди
                            # тех, которые укладываются в заданный бюджет.
                            if total_price > budget:
                                stats["over_budget"] += 1
                                logger.debug(
                                    "      Сборка с корпусом '%s' превышает "
                                    "бюджет: %s > %s",
                                    case["name"], total_price, budget
                                )
                                continue

                            if score > best_score:
                                best_score = score
                                stats["best_build_updates"] += 1

                                logger.info(
                                    "Новый лучший вариант в бюджете! Оценка=%.5f, "
                                    "цена=%s, остаток=%s",
                                    score, total_price, budget - total_price
                                )
                                logger.info(
                                    "  CPU: %s | GPU: %s | MB: %s",
                                    cpu["name"],
                                    gpu["name"] if gpu else "нет",
                                    motherboard["name"]
                                )
                                logger.info(
                                    "  RAM: %s | Кулер: %s | БП: %s | Корпус: %s",
                                    ram["name"], cooler["name"],
                                    psu["name"], case["name"]
                                )

                                best_build = candidate_build
                       

    logger.info("-" * 75)
    logger.info("Подбор завершён. Статистика:")
    for stat_name, stat_value in stats.items():
        logger.info("  %-32s %s", stat_name, stat_value)

    if best_build is not None:
        logger.info(
            "Лучшая сборка в рамках бюджета: итог=%s, остаток=%s, оценка=%.5f",
            best_build["total_price"],
            best_build["remaining_budget"],
            best_build["score"]
        )
        result = best_build
    elif cheapest_build is not None:
        logger.warning(
            "Сборка в бюджет не поместилась. "
            "Минимальная цена найденной совместимой сборки: %s руб. "
            "(бюджет: %s руб., превышение: %s руб.)",
            cheapest_build["total_price"],
            budget,
            cheapest_build["total_price"] - budget
        )
        result = cheapest_build
    else:
        logger.warning(
            "Совместимая сборка не найдена. Проверьте DEBUG-лог: "
            "он покажет, на каких проверках отбрасываются компоненты."
        )
        result = None

    if result is not None:
        components = result["components"]
        unsatisfied = []

        actual_cpu_cores = components["cpu"]["cores"]
        if desired_cpu_cores is not None and actual_cpu_cores != desired_cpu_cores:
            unsatisfied.append(
                f"желаемое количество ядер CPU: {desired_cpu_cores} (выбрано {actual_cpu_cores})"
            )
        if needed_cpu_cores is not None and actual_cpu_cores != needed_cpu_cores:
            unsatisfied.append(
                f"необходимое количество ядер CPU: {needed_cpu_cores} (выбрано {actual_cpu_cores})"
            )

        actual_ram_capacity = num(components["ram"], "total_capacity", -1)
        actual_ram_modules = num(components["ram"], "module_count", -1)
        actual_ram_type = components["ram"].get("mem_type")
        if desired_ram_capacity is not None and actual_ram_capacity != desired_ram_capacity:
            unsatisfied.append(
                f"объём RAM: {desired_ram_capacity} ГБ (выбрано {actual_ram_capacity} ГБ)"
            )
        if desired_ram_module_count is not None and actual_ram_modules != desired_ram_module_count:
            unsatisfied.append(
                f"количество модулей RAM: {desired_ram_module_count} (выбрано {actual_ram_modules})"
            )
        if desired_ram_tipe is not None and norm(actual_ram_type) != norm(desired_ram_tipe):
            unsatisfied.append(
                f"тип RAM: {desired_ram_tipe} (выбрано {actual_ram_type})"
            )

        if desired_vram_capacity is not None and components.get("gpu") is not None:
            actual_vram = components["gpu"]["video_mem_capacity"]
            if actual_vram != desired_vram_capacity:
                unsatisfied.append(
                    f"объём видеопамяти: {desired_vram_capacity} (выбрано {actual_vram})"
                )

        if unsatisfied:
            logger.warning(
                "Не все пожелания удалось выполнить из-за бюджета или ограничений "
                "совместимости: %s",
                "; ".join(unsatisfied)
            )
        else:
            logger.info("Все заданные пожелания к CPU, RAM и VRAM выполнены.")

    logger.info("Лог сохранён: %s", log_file or "запись в файл отключена")
    logger.info("=" * 75)
    return result


# ---------------------------------------------------------------------
# Пример использования
# ---------------------------------------------------------------------

if __name__ == "__main__":
    print("Время начала:",time.strftime("%H:%M:%S"))
    start = time.time()
    sata_sizes=[]
    nvme_sizes=[1024]
    hdd_sizes=[]
    db_file_name = "pc_components.db"
    cursor, conn = db_connect(db_file_name)

    result = build_pc(
        db_conn=conn,
        budget=250000,
        sata_count=len(sata_sizes), 
        nvme_count=len(nvme_sizes),
        hdd_count=len(hdd_sizes),
        sata_sizes=sata_sizes,
        nvme_sizes=nvme_sizes,
        hdd_sizes=hdd_sizes,
        need_gpu=True,
        candidate_limit=5,
        cpu_brand=None,   #'AMD'/'INTEL'
        desired_ram_capacity=None,
        desired_ram_module_count=None,
        desired_ram_tipe=5,
        desired_cpu_cores=None,
        needed_cpu_cores=None,
        desired_vram_capacity=None,
        start_psu_prise=0
    )

    if result is None:
        print("Не удалось подобрать совместимую сборку.")
    else:
        if result.get("within_budget", True):
            print("\nОптимальная сборка в рамках бюджета")
        else:
            print("\nПод выбранные параметры минимальная цена сборки — "
                  f"{result['total_price']} руб.")
        print("=" * 60)

        for category, component in result["components"].items():
            if isinstance(component, list):
                for item in component:
                    print(
                        f"{category}: {item['name']} — "
                        f"{item['price']} руб. — {item['link']}"
                    )
            elif component is not None:
                print(
                    f"{category}: {component['name']} — "
                    f"{component['price']} руб. — {component['link']}"
                )

        print("=" * 60)
        print(f"Итого: {result['total_price']} руб.")
        print(f"Остаток: {result['remaining_budget']} руб.")
        print(f"Оценка: {result['score']:.4f}")
    end = time.time()
    print("Время конца:", time.strftime("%H:%M:%S"))
    print(f"Время выполнения: {end - start:.4f} сек")
    