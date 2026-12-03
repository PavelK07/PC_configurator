import sqlite3

def db_connect(db_file_name):
    conn = sqlite3.connect(db_file_name)
    cursor = conn.cursor()
    return cursor, conn

def ensure_tables(cursor, conn):
    cursor.executescript("""
        CREATE TABLE IF NOT EXISTS cpu (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            link TEXT NOT NULL,
            brand TEXT NOT NULL,
            series INTEGER, -- номер серии 3 или 5 или 7 или 9
            cores INTEGER NOT NULL,
            tdp INTEGER NOT NULL,
            performance FLOAT, --производительность с technical.city
            socket TEXT NOT NULL,
            release_year INTEGER,
            mem_type INTEGER NOT NULL,
            max_mem INTEGER,
            integrated_graphics BOOLEAN NOT NULL, --есть или нет
            pci_e_controller_version INTEGER,
            pci_e_lines_count INTEGER
        );

        CREATE TABLE IF NOT EXISTS ram (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            link TEXT NOT NULL,
            brand TEXT,
            mem_type INTEGER NOT NULL, --3,4 или 5 ддр
            module_count INTEGER NOT NULL, --количество в комплекте
            total_capacity INTEGER NOT NULL, --суммарный объем модулей
            module_capacity INTEGER,
            frequency INTEGER,
            timings TEXT, --пример: 'CL16-18-18-38' - 'Латентность' + 'Тайминги' 
            release_year INTEGER
        );
        
        CREATE TABLE IF NOT EXISTS mother_boards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            link TEXT NOT NULL,
            brand TEXT,
            series TEXT,
            chipset TEXT,
            form_factor TEXT NOT NULL,
            socket TEXT NOT NULL,
            mem_type INTEGER NOT NULL,
            mem_slots INTEGER NOT NULL,
            max_mem INTEGER,
            pci_e_slots_count INTEGER,
            main_pci_e_slot_version INTEGER, --версия главного pci х16
            nvme_slots_count INTEGER NOT NULL,
            nvme_form_factors_support TEXT, -- если несколько то через пробел: 22110 25110 
            main_nvme_slot_pci_e_version INTEGER, -- максимальная версия на nvme слотах
            sata_ports_count INTEGER NOT NULL,
            sata_cable_count INTEGER,
            lan_ports_count INTEGER,
            usb_a_ports_count INTEGER,
            usb_3_2_gen2_ports_count INTEGER,
            usb_c_ports_count INTEGER,
            usb_c_version TEXT,
            hdmi_ports_count INTEGER,
            dp_ports_count INTEGER,
            vga_ports_count INTEGER,
            dvi_ports_count INTEGER,
            pwm_connector_count INTEGER, -- "4-Pin PWM коннекторы для вентиляторов"
            argb_connectors_count INTEGER, --"Разъем для подключения ленты aRGB" = "3x3-pin" (берем первое число) => 3
            rgb_connectors_count INTEGER, --"Разъем для подключения ленты RGB" = "1x4-pin"  (берем первое число) => 1
            main_power_connector INTEGER, -- 24
            cpu_power_connector TEXT,  --4 или 8 или 8+4 или 8+8 ; "8 pin + 4 pin" => "8+4"
            color TEXT,
            release_year INTEGER
        );
        
        CREATE TABLE IF NOT EXISTS gpu (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            link TEXT NOT NULL,
            brand TEXT,
            release_year INTEGER,
            color TEXT,
            model TEXT, -- NVIDIA GeForce RTX 5070, поле "Видеочипсет"
            length FLOAT, --в миллиметрах
            height FLOAT, --количество занимаемых слотов по высоте
            low_profile BOOLEAN, --да или нет
            tdp INTEGER, --энергопотребление, поле "Максимальное энергопотребление", либо с technical.city
            performance FLOAT, --производительность с technical.city
            recommended_power_block_power INTEGER,
            additional_power_connectors_type INTEGER, --8 or 16 pin
            additional_power_connectors_count INTEGER, --если доп питалние например "8+8 pin" то здесь 2
            coolers_count INTEGER,
            video_mem_capacity INTEGER NOT NULL,
            mem_bus_width INTEGER,
            max_mem_bandwidth INTEGER,
            pci_e_version INTEGER,
            pci_e_lines_count INTEGER,
            hdmi_ports_count INTEGER,
            dp_ports_count INTEGER,
            vga_ports_count INTEGER,
            dvi_ports_count INTEGER,
            hdmi_version TEXT,
            dp_version TEXT,
            max_displays INTEGER,
            max_resolution TEXT,
            rgb BOOLEAN --есть или нет
        );

        CREATE TABLE IF NOT EXISTS ssd_sata(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            link TEXT NOT NULL,
            brand TEXT,
            form_factor TEXT, --2.5 или 3.5
            capacity INTEGER NOT NULL,
            buffer BOOLEAN,   --есть или нет
            max_speed_write INTEGER,
            max_speed_read INTEGER,
            max_rec_lifespan INTEGER --"Ресурс TBW"   
        );

        CREATE TABLE IF NOT EXISTS ssd_nvme(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            link TEXT NOT NULL,
            brand TEXT,
            form_factor TEXT, -- 2280 или 22110 и т.д. без M.2
            capacity INTEGER NOT NULL,
            buffer BOOLEAN,  --есть или нет, поле DRAM буфер(межет быть, может не быть)
            max_speed_write INTEGER,
            max_speed_read INTEGER,
            max_rec_lifespan INTEGER, --"Ресурс TBW"   
            pci_e_version INTEGER
        );

        CREATE TABLE IF NOT EXISTS hdd (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            link TEXT NOT NULL,
            brand TEXT,
            form_factor TEXT, --2.5 или 3.5
            capacity INTEGER NOT NULL,
            buffer BOOLEAN,  --есть или нет, можно понять по "Буферная память" - если хоть сколькото есть, то True
            max_data_trans_speed INTEGER --Максимальная скорость передачи данных
        );  

        CREATE TABLE IF NOT EXISTS power_blocks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            link TEXT NOT NULL,
            brand TEXT,
            power INTEGER NOT NULL,
            form_factor TEXT,
            color TEXT,
            main_power_connector TEXT, --20+4 pin = [20,4]
            cpu_power_connector TEXT,  --2x(4+4) pin => [[4,4],[4,4]],   4+4 pin => [[4,4]]
            gpu_power_connector TEXT,  -- 2х(6+2) pin => [[6,2],[6,2]], 9х(6+2) + 2x16 pin (12V-2x6) => [[6,2],[6,2],[6,2],[6,2],[6,2],[6,2],[6,2],[6,2],[6,2],[16],[16]] 
            sata_power_connector_count INTEGER,
            molex_count INTEGER,
            standard_80_plus TEXT
        );      
        
        CREATE TABLE IF NOT EXISTS cpu_coolers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            link TEXT NOT NULL,
            brand TEXT,
            fan_count INTEGER NOT NULL,
            fan_size INTEGER,
            bearing_type TEXT, --Тип подшипника
            height FLOAT, --в миллиметрах, для сжо - "Толщина помпы"
            color TEXT,
            heat_pipes_count INTEGER,
            heat_dissipation INTEGER,
            sockets TEXT NOT NULL,     --строкой список сокетов через запятую или пробел
            rgb BOOLEAN NOT NULL,    --есть или нет
            rgb_type TEXT, -- ARGB или RGB
            is_liquid_cooling_system BOOLEAN, 
            radiator_length INTEGER
        );

        CREATE TABLE IF NOT EXISTS cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price INTEGER NOT NULL,
            link TEXT NOT NULL,
            form_factor TEXT,   -- Midi-Tower
            mother_board_form_factor TEXT, --через пробел ATX mATX mini-ITX
            power_block_form_factor TEXT,
            color TEXT,
            height INT NOT NULL, --в миллиметрах
            width INT NOT NULL, --в миллиметрах
            depth INT NOT NULL, --в миллиметрах
            disk_2_5_slot_count INTEGER, --колво отсеков 2,5" под диски
            disk_3_5_slot_count INTEGER, --колво отсеков 3,5" под диски
            max_cpu_cooler_height INTEGER,
            max_gpu_length INTEGER,
            lcs_sizes TEXT -- через пробел, например: 120 240 280 
        );
    """)
    conn.commit()

def save_row(cursor, conn, table_name, row_dict):
    columns = ", ".join(row_dict.keys())
    placeholders = ", ".join(["?"] * len(row_dict))
    sql = f"INSERT INTO {table_name} ({columns}) VALUES ({placeholders})"
    cursor.execute(sql, tuple(row_dict.values()))
    conn.commit()

def product_exists_by_link(conn: sqlite3.Connection, table: str, link: str) -> bool:
    return conn.execute(f"SELECT 1 FROM {table} WHERE link = ? LIMIT 1", (link,)).fetchone() is not None