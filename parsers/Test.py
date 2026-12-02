import time
import re
import sqlite3

import undetected_chromedriver as uc
uc.Chrome.__del__ = lambda self: None
from selenium.webdriver.common.by import By

from bs4 import BeautifulSoup
from PC_configurator.db_func import db_connect, ensure_tables, save_row


def browser_connection():
    options = uc.ChromeOptions()
    options.page_load_strategy = "eager"

    options.add_argument("--window-size=1920,1080")
    options.add_argument("--blink-settings=imagesEnabled=false")
    options.add_argument("--disable-extensions")

    options.add_argument('--headless=new')
    options.add_argument('--disable-gpu')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')

    driver = uc.Chrome(options=options, version_main=157)
    driver.set_page_load_timeout(10)
    return driver


def category_link_parser(driver, base_url):
    all_category_links = []
    page = 1
    while True:
        driver.get(f"{base_url}?p={page}")
        time.sleep(2)

        try:
            end_test = driver.find_element(By.XPATH, "//h3[contains(text(), 'Нет подходящих товаров')]")
        except:
            end_test = False
        if end_test:
            break

        html = driver.execute_script("return document.documentElement.outerHTML")
        print(f"Получили HTML {base_url}?p={page}")
        all_category_links.extend(page_links_parser(html))
        page += 1

    return all_category_links


def page_links_parser(html, base_url="https://www.citilink.ru", properties="properties/"):
    all_page_links = []
    soup = BeautifulSoup(html, 'html.parser')
    product_cards = soup.select('div[data-meta-name="ProductVerticalSnippet"]')

    for product_card in product_cards:
        link = product_card.find("a").get("href")
        all_page_links.append(base_url + link + properties)

    return all_page_links


def product_characteristics_parser(driver, URL):
    result = {}
    driver.get(URL)
    time.sleep(3)
    html = driver.execute_script("return document.documentElement.outerHTML")
    soup = BeautifulSoup(html, "html.parser")

    result["link"] = URL
    try:
        price = soup.find("div",class_="Price_PriceContainer__bDdas").find("span", string=True).text
        result["price"] = price
    except:
        price = None
        result["price"] = price

    try:
        title = soup.find("h1", string=True).text
        result["name"] = title.split(",")[0]
    except:
        title = None
        result["name"] = title

    for section in soup.select("li"):
        h4 = section.find("h4")
        if not h4:
            continue

        lines = section.find_all("div", recursive=False)
        for line in lines:
            blocks = line.find_all(recursive=False)
            if len(blocks) != 2:
                continue

            name = blocks[0].get_text(" ", strip=True)
            value = blocks[1].get_text(" ",strip=True)

            if name:
                result[name] = value

    return result


def technical_city_parse_cpu(name, driver, base_url="https://technical.city/ru/cpu/"):
    URL = base_url
    mas = name.split(' ')
    for i in range(2,len(mas),1):
        URL += mas[i] + "-"
    URL = URL[0:-1:1]

    driver.get(URL)
    html = driver.execute_script("return document.documentElement.outerHTML")
    soup = BeautifulSoup(html, "html.parser")
    time.sleep(1)
    try:
        performance = soup.find("div", style=lambda s: s and "#a42bc6" in s and "font-weight: bold" in s).get_text(" ", strip=True)
    except:
        performance = None

    return performance


def technical_city_parse_gpu(name, driver, base_url="https://technical.city/ru/gpu/"):
    name_norm = re.sub(r'(?i)(\d)(TI|SUPER|XT|XTX|GRE)\b', r'\1 \2', name)
    URL = None
    # 1. NVIDIA GeForce: RTX / GTX / GTS / GT
    m = re.search(
        r'\b(RTX|GTX|GTS|GT)\s*(\d{3,4})\s*(Ti(?:\s*Super)?|Super)?\b',
        name_norm,
        re.I,
    )
    if m:
        prefix = m.group(1).upper()
        number = m.group(2)
        suffix = m.group(3)

        core = f"{prefix}-{number}"
        if suffix:
            # Нормализуем регистр суффикса: "ti super" -> "Ti-Super", "ti" -> "Ti", "super" -> "Super"
            parts = [p.capitalize() for p in re.split(r'\s+', suffix.strip()) if p]
            core += "-" + "-".join(parts)

        URL = f"{base_url}GeForce-{core}"

    # 2. AMD Radeon: RX
    else:
        m = re.search(r'\b(RX)\s*(\d{3,4})\s*(XTX|XT|GRE)?\b', name_norm, re.I)
        if m:
            core = f"RX-{m.group(2)}"
            if m.group(3):
                core += f"-{m.group(3).upper()}"
            URL = f"{base_url}Radeon-{core}"

    if URL is None:
        performance = None
        return performance

    driver.get(URL)
    html = driver.execute_script("return document.documentElement.outerHTML")
    soup = BeautifulSoup(html, "html.parser")
    try:
        performance = soup.find("div", style=lambda s: s and "#a42bc6" in s and "font-weight: bold" in s).get_text(" ", strip=True)
    except:
        performance = None

    return performance


# ---------- Вспомогательные функции приведения типов и маппинга ----------

def to_int(val):
    if val is None:
        return None
    m = re.search(r"-?\d+", str(val).replace("\xa0", "").replace(" ", ""))
    return int(m.group(0)) if m else None


def to_float(val):
    if val is None:
        return None
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(val).replace("\xa0", "").replace(" ", ""))
    return float(m.group(0).replace(",", ".")) if m else None


def to_bool(val):
    if isinstance(val, bool):
        return val
    if val is None:
        return False
    low = str(val).strip().lower()
    return low in {"да", "есть", "true", "1", "поддерживается"}


def to_gb(val):
    if val is None:
        return None
    s = str(val).replace("\xa0", " ").strip()
    num = to_float(s)
    if num is None:
        return None
    if "тб" in s.lower() or "tb" in s.lower():
        return int(round(num * 1024))
    return int(round(num))


def parse_psu_connectors(raw_str):
    if not raw_str:
        return None

    s = str(raw_str).replace("х", "x").replace("Х", "x")
    # Убираем пояснения в скобках, если внутри нет '+' (например, "(12V-2x6)")
    s = re.sub(r"\((?![^()]*\+)[^()]*\)", "", s)
    s = re.sub(r"\bpin\b", "", s, flags=re.I).strip()

    if not s:
        return None

    # Разбиваем по '+' только вне круглых скобок
    parts = []
    buf = []
    depth = 0
    for ch in s:
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "+" and depth == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf).strip())

    # Если исходная строка была простым "6+2" без скобок и множителя
    if len(parts) == 2 and all(p.isdigit() for p in parts):
        return str([int(parts[0]), int(parts[1])])

    res = []
    for part in parts:
        if not part:
            continue

        # Формат: 2x(6+2) или 2x(4+4)
        m_grp = re.fullmatch(r"(\d+)\s*x\s*\((\d+(?:\s*\+\s*\d+)+)\)", part, re.I)
        if m_grp:
            count = int(m_grp.group(1))
            pins = [int(x.strip()) for x in m_grp.group(2).split("+")]
            res.extend([pins for _ in range(count)])
            continue

        # Формат: (6+2) или (4+4)
        m_sgrp = re.fullmatch(r"\((\d+(?:\s*\+\s*\d+)+)\)", part)
        if m_sgrp:
            pins = [int(x.strip()) for x in m_sgrp.group(1).split("+")]
            res.append(pins)
            continue

        # Формат: 2x8 или 4x6
        m_mul = re.fullmatch(r"(\d+)\s*x\s*(\d+)", part, re.I)
        if m_mul:
            count = int(m_mul.group(1))
            pin = int(m_mul.group(2))
            res.extend([[pin] for _ in range(count)])
            continue

        # Формат: 8 или 16
        if part.isdigit():
            res.append([int(part)])

    return str(res) if res else None


def prepare_row(table_name, raw, driver):
    price = to_int(raw.get("price"))
    name = raw.get("name")
    link = raw.get("link")
    if not name or price is None or not link:
        return None

    brand = raw.get("Бренд")

    if table_name == "cpu":
        m_series = re.search(r"\b([3579])\b", name) or re.search(r"(?:Pro\s+|i)([3579])", name)
        m_ddr = re.search(r"DDR(\d)", str(raw.get("Тип памяти", "")), re.I)
        m_pcie = re.search(r"(\d+)", str(raw.get("Версия PCI Express", "")))
        perf_raw = technical_city_parse_cpu(name, driver)
        return {
            "name": name,
            "price": price,
            "link": link,
            "brand": brand or "",
            "series": int(m_series.group(1)) if m_series else None,
            "cores": to_int(raw.get("Количество ядер")) or 0,
            "tdp": to_int(raw.get("Тепловыделение")) or 0,
            "performance": to_float(perf_raw),
            "socket": raw.get("Сокет") or "",
            "release_year": to_int(raw.get("Год релиза")),
            "mem_type": int(m_ddr.group(1)) if m_ddr else 4,
            "max_mem": to_gb(raw.get("Максимальный объем памяти")),
            "integrated_graphics": to_bool(raw.get("Встроенное графическое ядро")),
            "pci_e_controller_version": int(m_pcie.group(1)) if m_pcie else None,
            "pci_e_lines_count": to_int(raw.get("Количество каналов PCI Express")),
        }

    if table_name == "gpu":
        perf_raw = technical_city_parse_gpu(name, driver)
        cool_str = str(raw.get("Конструкция системы охлаждения", "")).lower()
        slots_map = {"однослот": 1.0, "двухслот": 2.0, "трехслот": 3.0, "трёхслот": 3.0, "четырехслот": 4.0}
        height_slots = next((v for k, v in slots_map.items() if k in cool_str), to_float(cool_str))

        pwr_str = str(raw.get("Разъемы дополнительного питания", ""))
        pwr_type = 16 if ("16" in pwr_str) else (8 if ("8" in pwr_str or "6" in pwr_str) else None)
        pwr_cnt = len(re.findall(r"\b(?:6|8|12|16)\b", pwr_str)) or 0

        iface = str(raw.get("Интерфейс", ""))
        m_pcie_v = re.search(r"PCI-E\s*(\d+)", iface, re.I)
        m_pcie_l = re.search(r"[xх](\d+)", iface, re.I)

        return {
            "name": name,
            "price": price,
            "link": link,
            "brand": brand,
            "release_year": to_int(raw.get("Год релиза")),
            "color": raw.get("Цвет"),
            "model": re.sub(r"\s+", " ", str(raw.get("Видеочипсет", ""))).strip() or None,
            "length": to_float(raw.get("Длина видеокарты")),
            "height": height_slots,
            "low_profile": to_bool(raw.get("Низкопрофильная карта")),
            "tdp": to_int(raw.get("Максимальное энергопотребление")),
            "performance": to_float(perf_raw),
            "recommended_power_block_power": to_int(raw.get("Рекомендуемая мощность блока питания")),
            "additional_power_connectors_type": pwr_type,
            "additional_power_connectors_count": pwr_cnt,
            "coolers_count": to_int(raw.get("Количество вентиляторов")),
            "video_mem_capacity": to_gb(raw.get("Объем видеопамяти")) or 0,
            "mem_bus_width": to_int(raw.get("Разрядность шины видеопамяти")),
            "max_mem_bandwidth": to_int(raw.get("Максимальная пропускная способность памяти")),
            "pci_e_version": int(m_pcie_v.group(1)) if m_pcie_v else None,
            "pci_e_lines_count": int(m_pcie_l.group(1)) if m_pcie_l else None,
            "hdmi_ports_count": to_int(raw.get("Разъемов HDMI")),
            "dp_ports_count": to_int(raw.get("Количество разъемов DisplayPort")),
            "vga_ports_count": to_int(raw.get("Разъемов VGA")),
            "dvi_ports_count": to_int(raw.get("Разъемов DVI")),
            "hdmi_version": raw.get("Версия разъема HDMI"),
            "dp_version": raw.get("Версия разъема DisplayPort"),
            "max_displays": to_int(raw.get("Количество поддерживаемых мониторов")),
            "max_resolution": raw.get("Максимальное разрешение"),
            "rgb": to_bool(raw.get("Подсветка")),
        }

    if table_name == "ram":
        m_ddr = re.search(r"DDR(\d)", str(raw.get("Тип памяти", "")), re.I)
        cl = raw.get("Латентность (CAS)") or ""
        delay = raw.get("Задержка") or ""
        timings = f"CL{delay}" if (cl and delay and str(delay).startswith(re.sub(r"\D", "", cl))) else (f"{cl}-{delay}".strip("-") or None)
        return {
            "name": name,
            "price": price,
            "link": link,
            "brand": brand,
            "mem_type": int(m_ddr.group(1)) if m_ddr else 4,
            "module_count": to_int(raw.get("Количество модулей")) or 1,
            "total_capacity": to_gb(raw.get("Суммарный объем памяти всего комплекта")) or 0,
            "module_capacity": to_gb(raw.get("Объем одного модуля")),
            "frequency": to_int(raw.get("Тактовая частота")),
            "timings": timings,
            "release_year": to_int(raw.get("Год релиза")),
        }

    if table_name == "mother_boards":
        m_ddr = re.search(r"DDR(\d)", str(raw.get("Тип памяти", "")), re.I)
        main_pcie = None
        max_nvme_pcie = None
        usb_a = 0
        usb_32_g2 = 0
        usb_c = 0

        nvme_ffs = []
        ff_pattern = re.compile(r"\b(2230|2242|2260|2280|22110|25110)\b")

        for k, v in raw.items():
            kl = str(k).lower()
            vl = str(v).lower() if v is not None else ""

            m_x16 = re.search(r"слотов\s+pci-?e\s+(\d+)(?:\.\d+)?\s*[xх]16", kl)
            if m_x16 and (to_int(v) or 0) > 0:
                ver = int(m_x16.group(1))
                main_pcie = max(main_pcie, ver) if main_pcie else ver

            if "m.2" in kl or "m2" in kl or "nvme" in kl:
                nvme_ffs.extend(ff_pattern.findall(kl))
                nvme_ffs.extend(ff_pattern.findall(vl))

                m_nv = re.search(r"pci-?e\s*(\d+)", f"{kl} {vl}")
                if m_nv:
                    ver = int(m_nv.group(1))
                    max_nvme_pcie = max(max_nvme_pcie, ver) if max_nvme_pcie else ver

            if "внешних портов usb" in kl and "type-a" in kl:
                usb_a += to_int(v) or 0
            if "usb 3.2 gen 2" in kl or "usb 3.2 gen2" in kl:
                usb_32_g2 += to_int(v) or 0
            if "внешних портов usb" in kl and "type-c" in kl:
                usb_c += to_int(v) or 0

        argb_m = re.match(r"(\d+)\s*[xх]", str(raw.get("Разъем для подключения ленты aRGB", "")), re.I)
        rgb_m = re.match(r"(\d+)\s*[xх]", str(raw.get("Разъем для подключения ленты RGB", "")), re.I)
        cpu_pwr = "+".join(re.findall(r"\d+", str(raw.get("Разъем питания процессора", "")))) or None
        model_str = str(raw.get("Модель", ""))

        return {
            "name": name,
            "price": price,
            "link": link,
            "brand": brand,
            "series": model_str.split()[0] if model_str else None,
            "chipset": raw.get("Чипсет"),
            "form_factor": raw.get("Форм-фактор") or "",
            "socket": raw.get("Сокет") or "",
            "mem_type": int(m_ddr.group(1)) if m_ddr else 4,
            "mem_slots": to_int(raw.get("Количество слотов памяти")) or 0,
            "max_mem": to_gb(raw.get("Максимальный объем оперативной памяти")),
            "pci_e_slots_count": to_int(raw.get("Всего слотов PCI-E")),
            "main_pci_e_slot_version": main_pcie,
            "nvme_slots_count": to_int(raw.get("Разъемов M.2")) or 0,
            "nvme_form_factors_support": " ".join(dict.fromkeys(nvme_ffs)) if nvme_ffs else None,
            "main_nvme_slot_pci_e_version": max_nvme_pcie,
            "sata_ports_count": to_int(raw.get("Количество разъемов SATA")) or 0,
            "sata_cable_count": to_int(raw.get("Количество кабелей SATA")),
            "lan_ports_count": 1 if raw.get("Сетевой интерфейс (Ethernet RJ-45)") else 0,
            "usb_a_ports_count": usb_a,
            "usb_3_2_gen2_ports_count": usb_32_g2,
            "usb_c_ports_count": usb_c,
            "usb_c_version": raw.get("Версия USB Type-C"),
            "hdmi_ports_count": to_int(raw.get("Разъемов HDMI")),
            "dp_ports_count": to_int(raw.get("Разъемов Display Port")),
            "vga_ports_count": to_int(raw.get("Разъемов D-Sub (VGA)")),
            "dvi_ports_count": to_int(raw.get("Разъемов DVI")),
            "pwm_connector_count": to_int(raw.get("4-Pin PWM коннекторы для вентиляторов")),
            "argb_connectors_count": int(argb_m.group(1)) if argb_m else None,
            "rgb_connectors_count": int(rgb_m.group(1)) if rgb_m else None,
            "main_power_connector": to_int(raw.get("Разъем питания материнской платы")),
            "cpu_power_connector": cpu_pwr,
            "color": raw.get("Цвет"),
            "release_year": to_int(raw.get("Год релиза")),
        }

    if table_name == "hdd":
        buf = to_int(raw.get("Буферная память"))
        return {
            "name": name,
            "price": price,
            "link": link,
            "brand": brand,
            "form_factor": str(raw.get("Форм-фактор", "")).replace('"', "").strip() or None,
            "capacity": to_gb(raw.get("Объем накопителя")) or 0,
            "buffer": bool(buf and buf > 0),
            "max_data_trans_speed": to_int(raw.get("Максимальная скорость передачи данных")),
        }

    if table_name == "ssd_sata":
        return {
            "name": name,
            "price": price,
            "link": link,
            "brand": brand,
            "form_factor": str(raw.get("Форм-фактор", "")).replace('"', "").strip() or None,
            "capacity": to_gb(raw.get("Объем накопителя")) or 0,
            "buffer": to_bool(raw.get("DRAM буфер")),
            "max_speed_write": to_int(raw.get("Максимальная скорость записи")),
            "max_speed_read": to_int(raw.get("Максимальная скорость чтения")),
            "max_rec_lifespan": to_int(raw.get("Ресурс TBW")),
        }

    if table_name == "ssd_nvme":
        m_pcie = re.search(r"PCIe?\s*(\d+)", str(raw.get("Интерфейс", "")), re.I)
        return {
            "name": name,
            "price": price,
            "link": link,
            "brand": brand,
            "form_factor": re.sub(r"M\.2\s*", "", str(raw.get("Форм-фактор", "")), flags=re.I).strip() or None,
            "capacity": to_gb(raw.get("Объем накопителя")) or 0,
            "buffer": to_bool(raw.get("DRAM буфер")),
            "max_speed_write": to_int(raw.get("Максимальная скорость записи")),
            "max_speed_read": to_int(raw.get("Максимальная скорость чтения")),
            "max_rec_lifespan": to_int(raw.get("Ресурс TBW")),
            "pci_e_version": int(m_pcie.group(1)) if m_pcie else None,
        }

    if table_name == "power_blocks":
        return {
            "name": name,
            "price": price,
            "link": link,
            "brand": brand,
            "power": to_int(raw.get("Мощность")) or 0,
            "form_factor": raw.get("Форм-фактор"),
            "color": raw.get("Цвет"),
            "main_power_connector": parse_psu_connectors(raw.get("Питание материнской платы")),
            "cpu_power_connector": parse_psu_connectors(raw.get("Питание процессора")),
            "gpu_power_connector": parse_psu_connectors(raw.get("Питание видеокарты")),
            "sata_power_connector_count": to_int(raw.get("Разъемы SATA")),
            "molex_count": to_int(raw.get("Разъемы Peripheral (Molex)")),
            "standard_80_plus": raw.get("Сертифицирован в стандарте"),
        }

    if table_name == "cpu_coolers":
        words_cnt = {"один": 1, "два": 2, "три": 3, "четыре": 4}
        fan_raw = str(raw.get("Количество вентиляторов", "")).strip().lower()
        fan_cnt = words_cnt.get(fan_raw, to_int(fan_raw)) or 1
        rgb_type = raw.get("Тип подсветки")
        has_rgb = bool(rgb_type) or ("подсветка" in str(raw.get("Особенности системы охлаждения", "")).lower())
        is_lcs = "сжо" in name.lower() or "водян" in name.lower() or bool(raw.get("Размер радиатора"))
        return {
            "name": name,
            "price": price,
            "link": link,
            "brand": brand,
            "fan_count": fan_cnt,
            "fan_size": to_int(raw.get("Размер вентилятора")),
            "bearing_type": raw.get("Тип подшипника"),
            "height": to_float(raw.get("Высота кулера") or raw.get("Толщина помпы")),
            "color": raw.get("Цвет товара") or raw.get("Цвет"),
            "heat_pipes_count": to_int(raw.get("Тепловые трубки")),
            "heat_dissipation": to_int(raw.get("Макс, рассеиваемая мощность (TDP, Вт)")),
            "sockets": raw.get("Socket") or "",
            "rgb": has_rgb,
            "rgb_type": rgb_type,
            "is_liquid_cooling_system": is_lcs,
            "radiator_length": to_int(raw.get("Размер радиатора")),
        }

    if table_name == "cases":
        dims = re.findall(r"\d+", str(raw.get("Размеры корпуса ШхВхГ (внешние)", "")))
        width = int(dims[0]) if len(dims) >= 1 else 0
        height = int(dims[1]) if len(dims) >= 2 else 0
        depth = int(dims[2]) if len(dims) >= 3 else 0

        mb_ff = " ".join(x.strip() for x in str(raw.get("Форм-фактор совместимых материнских плат", "")).split(",") if x.strip()) or None
        lcs = []
        for k, v in raw.items():
            m_lcs = re.search(r"Возможность установки СВО\s+(\d+)\s*мм", k, re.I)
            if m_lcs and to_bool(v):
                lcs.append(int(m_lcs.group(1)))

        return {
            "name": name,
            "price": price,
            "link": link,
            "form_factor": raw.get("Типоразмер"),
            "mother_board_form_factor": mb_ff,
            "power_block_form_factor": raw.get("Форм-фактор БП"),
            "color": raw.get("Цвет корпуса") or raw.get("Цвет"),
            "height": height,
            "width": width,
            "depth": depth,
            "disk_2_5_slot_count": to_int(raw.get('Отсеки 2,5" внутренние')),
            "disk_3_5_slot_count": to_int(raw.get('Отсеки 3,5" внутренние')),
            "max_cpu_cooler_height": to_int(raw.get("Максимальная высота кулера процессора")),
            "max_gpu_length": to_int(raw.get("Максимальная длина видеокарты")),
            "lcs_sizes": " ".join(str(x) for x in sorted(set(lcs))) if lcs else None,
        }

    return None

def product_exists_by_link(conn: sqlite3.Connection, table: str, link: str) -> bool:
    return conn.execute(
        f"SELECT 1 FROM {table} WHERE link = ? LIMIT 1", (link,)
    ).fetchone() is not None


# ---------- Твой блок запуска ----------

CATEGORIES = {
    # "cpu": "https://www.citilink.ru/catalog/processory/",
    # "gpu": "https://www.citilink.ru/catalog/videokarty/",
    # "ram": "https://www.citilink.ru/catalog/moduli-pamyati/",
    # "mother_boards": "https://www.citilink.ru/catalog/materinskie-platy/",
    "hdd": "https://www.citilink.ru/catalog/zhestkie-diski/",
    # "ssd_sata": "https://www.citilink.ru/catalog/ssd-nakopiteli/",
    # "ssd_nvme": "https://www.citilink.ru/catalog/ssd-nakopiteli/",
    # "power_blocks": "https://www.citilink.ru/catalog/bloki-pitaniya/",
    # "cpu_coolers": "https://www.citilink.ru/catalog/sistemy-ohlazhdeniya-processora/",
    # "cases": "https://www.citilink.ru/catalog/korpusa/",
}

cursor, conn = db_connect("pc_components.db")
ensure_tables(cursor, conn)

driver = browser_connection()
try:
    for table_name, cat_url in CATEGORIES.items():
        links = category_link_parser(driver, cat_url)
        for link in links:
            if not product_exists_by_link(conn, table_name, link):
                raw_data = product_characteristics_parser(driver, link)

                # Разделение SATA и NVMe SSD, так как они в одном разделе Ситилинка
                if table_name == "ssd_sata" and raw_data.get("Разъем") == "M.2":
                    continue
                if table_name == "ssd_nvme" and raw_data.get("Разъем") != "M.2":
                    continue

                row = prepare_row(table_name, raw_data, driver)
                if row:
                    save_row(cursor, conn, table_name, row)
                    print(f"[{table_name}] Добавлено: {row['name']}")
finally:
    if driver is not None:
        try:
            driver.__del__ = lambda *args, **kwargs: None
        except Exception:
            pass
        try:
            driver.quit()
        except OSError:
            pass
        except Exception:
            pass
        driver = None
    conn.close()