import time

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By

from bs4 import BeautifulSoup

def browser_connection():
  options = uc.ChromeOptions()
  options.page_load_strategy = "eager"

  options.add_argument("--window-size=1920,1080")
  options.add_argument("--blink-settings=imagesEnabled=false")
  options.add_argument("--disable-extensions")

  options.add_argument('--headless')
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
        time.sleep(1)
        print(f"Получили HTML {base_url}?p={page}")

        try:
            end_test = driver.find_element(By.XPATH, "//h3[contains(text(), 'Нет подходящих товаров')]")
        except:
            end_test = False
        if end_test:
            break

        html = driver.execute_script("return document.documentElement.outerHTML")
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

    try:
        performance = soup.find("div", style=lambda s: s and "#a42bc6" in s and "font-weight: bold" in s).get_text(" ", strip=True)
    except:
        performance = None

    return performance

# def parser_to_db_data_converter():





driver = browser_connection()
start_time = time.time()

# print("Открыли ситилинк")
# links = category_link_parser(driver, "https://www.citilink.ru/catalog/materinskie-platy/")
# for i in links:
#     print(i)
# print(len(links))
# driver.quit()

# driver = browser_connection()
# driver.get("https://www.citilink.ru/product/materinskaya-plata-asus-prime-b840m-a-wifi-socketam5-amd-b840-4xddr5-m-2082732/properties/")
# time.sleep(2)
# html = driver.execute_script("return document.documentElement.outerHTML")
# soup = BeautifulSoup(html, "html.parser")
#
# try:
#     price = soup.find("h1", string=True).text
# except:
#     price = None
# print(price)

# charakter = product_characteristics_parser(driver,"https://www.citilink.ru/product/processor-amd-ryzen-threadripper-pro-7995wx-str5-100-000000884-2-5ghz-2166356/properties/")
# print(charakter)
# for i in charakter:
#     print(f"{i}: {charakter[i]}")

print(technical_city_parse_cpu("Процессор AMD GeForce RTX 3060", driver, base_url="https://technical.city/ru/cpu/"))

end_time = time.time()
execution_time = end_time - start_time
print(f"Время выполнения: {execution_time:.5f} секунд")

try:
    driver.quit()
except Exception:
    pass
driver.__del__ = lambda self: None