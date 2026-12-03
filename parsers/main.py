from data_normalizer import *
from parser_sitilink import *
from PC_configurator.db_func import *

CATEGORIES = {
    "cpu": "https://www.citilink.ru/catalog/processory/",
    "gpu": "https://www.citilink.ru/catalog/videokarty/",
    "ram": "https://www.citilink.ru/catalog/moduli-pamyati/",
    "mother_boards": "https://www.citilink.ru/catalog/materinskie-platy/",
    "hdd": "https://www.citilink.ru/catalog/zhestkie-diski/",
    "ssd_sata": "https://www.citilink.ru/catalog/ssd-nakopiteli/",
    "ssd_nvme": "https://www.citilink.ru/catalog/ssd-nakopiteli/",
    "power_blocks": "https://www.citilink.ru/catalog/bloki-pitaniya/",
    "cpu_coolers": "https://www.citilink.ru/catalog/sistemy-ohlazhdeniya-processora/",
    "cases": "https://www.citilink.ru/catalog/korpusa/",
}

MAX_RETRYS = 3


def main():
    cursor, conn = db_connect("pc_components.db")
    ensure_tables(cursor, conn)

    driver = browser_connection()
    try:
        for table_name, cat_url in CATEGORIES.items():

            links = None
            for attempt in range(MAX_RETRYS):
                try:
                    links = category_link_parser(driver, cat_url)
                    break
                except Exception as e:
                    print(f"[category_link_parser] {cat_url} ошибка ({attempt+1}/3): {e}")
                    if driver is not None:
                        safe_quit(driver)
                        driver = None
                    time.sleep(2)
                    driver = browser_connection()

            if not links:
                print(f"[main] Не удалось получить ссылки для {table_name}")
                continue

            for link in links:
                try:
                    if product_exists_by_link(conn, table_name, link):
                        continue

                    raw_data = None
                    for attempt in range(MAX_RETRYS):
                        try:
                            raw_data = product_characteristics_parser(driver, link)
                            break
                        except Exception as e:
                            print(f"[product_characteristics_parser] {link} ошибка ({attempt+1}/3): {e}")
                            if driver is not None:
                                safe_quit(driver)
                                driver = None
                            time.sleep(2)
                            driver = browser_connection()

                    if not raw_data:
                        print(f"[{table_name}] Не удалось получить данные: {link}")
                        continue

                    if table_name == "ssd_sata" and raw_data.get("Разъем") == "M.2":
                        continue
                    if table_name == "ssd_nvme" and raw_data.get("Разъем") != "M.2":
                        continue

                    row = prepare_row(table_name, raw_data, driver)
                    if row:
                        save_row(cursor, conn, table_name, row)
                        print(f"[{table_name}] Добавлено: {row['name']}")
                except Exception as e:
                    print(f"[main] Ошибка на {link}: {e}")
                    if driver is not None:
                        safe_quit(driver)
                        driver = None
                    time.sleep(2)
                    driver = browser_connection()
    finally:
        if driver is not None:
            safe_quit(driver)
            driver = None
        conn.close()

if __name__ == "__main__":
    main()