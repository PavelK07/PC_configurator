import time
import re

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By

from bs4 import BeautifulSoup

def browser_connection():
    uc.Chrome.__del__ = lambda self: None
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


def safe_quit(driver):
    if driver is None:
        return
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
            parts = [p.capitalize() for p in re.split(r'\s+', suffix.strip()) if p]
            core += "-" + "-".join(parts)

        URL = f"{base_url}GeForce-{core}"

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