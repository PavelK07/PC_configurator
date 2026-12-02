# parser
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options

import undetected_chromedriver as uc
from selenium.common import NoSuchElementException
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC

import time
from bs4 import BeautifulSoup

'''browser_connection подключение к браузеру'''
def browser_connection():
  options = uc.ChromeOptions()
  options.page_load_strategy = "eager"

  options.add_argument("--window-size=1920,1080")
  options.add_argument("--blink-settings=imagesEnabled=false")
  options.add_argument("--disable-extensions")

  driver = uc.Chrome(options=options, version_main=157)
  driver.set_page_load_timeout(10)
  return driver


# def browser_connection():
#   options = Options()
#   options.add_argument('--headless')
#   options.add_argument('--disable-gpu')
#   options.add_argument('--no-sandbox')
#   options.add_argument('--disable-dev-shm-usage')
#
#   options.add_experimental_option('excludeSwitches', ['enable-automation', 'enable-logging'])
#   options.add_experimental_option('useAutomationExtension', False)
#
#   options.add_argument(
#     'user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36')
#
#   service = Service(executable_path=r"D:\yandexdriver-26.11.0.1993-win64\yandexdriver.exe")
#
#   driver = webdriver.Chrome(service=service, options=options)
#
#   return driver

# def browser_connection():
#   options = Options()
#   options.page_load_strategy = "eager"
#
#   options.add_argument("--window-size=1920,1080")
#   options.add_argument("--blink-settings=imagesEnabled=false")
#   options.add_argument("--disable-extensions")
#   service = Service(executable_path=r"D:\yandexdriver-26.11.0.1993-win64\yandexdriver.exe")
#
#   driver = webdriver.Chrome(service=service, options=options)
#   driver.set_page_load_timeout(10)
#   return driver



def get_product_characteristics(driver, URL):
  driver.get(URL)
  try:
    WebDriverWait(driver, 3).until(EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Все характеристики')]")))
    button = driver.find_element(By.XPATH, "//button[contains(text(), 'Все характеристики')]")
    button.click()
  except Exception:
    print("Кнопка не нажата")
    pass

  html = driver.execute_script("return document.documentElement.outerHTML")
  soup = BeautifulSoup(html, "html.parser")

  specs = {}
  titles = soup.select(".product-characteristics__spec-title")
  values = soup.select(".product-characteristics__spec-value")

  for title, value in zip(titles, values):
    key = title.get_text(strip=True)
    val = value.get_text(strip=True)
    if key:
      specs[key] = val

  return specs


'''collecting_product_card_links возвращает массив ссылок одной страницы'''
def collecting_product_card_links(html):
  all_page_links = []
  soup = BeautifulSoup(html, 'html.parser')
  containers = soup.select("div.catalog-products")
  for container in containers:
    all_page_links.extend(link_parser_single_container(container))
  return all_page_links


'''link_parser_single_container возвращает массив ссылок одного контейнера'''
def link_parser_single_container(container, base_url="https://www.dns-shop.ru"):
  cards = container.find_all(recursive=False)
  links =[]
  for card in cards:
    link = card.find("a").get("href")
    links.append(base_url + link)
  return links


'''category_link_parser возвращает массив с сылками на все товары одной категории (CPU, GPU, motheer_board...)'''
def category_link_parser(driver, base_url):
  all_category_links = []
  driver.get(base_url)
  try:
    WebDriverWait(driver, 6).until(
      EC.presence_of_element_located((By.CSS_SELECTOR, "a[href*='/product/']"))
    )
  except:
    print("СТРАНИЦА ПРОПУЩЕНА. Часть ссылок потеряна")
  number_of_pages = int(driver.title.split(' ')[-1]) + 1
  for page_num in range(1, number_of_pages):
    driver.get(f"{base_url}?p={page_num}")
    try:
      WebDriverWait(driver, 6).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "a[href*='/product/']"))
      )
    except:
      print("СТРАНИЦА ПРОПУЩЕНА. Часть ссылок потеряна")

    html_content = driver.execute_script("return document.documentElement.outerHTML")
    all_category_links.extend(collecting_product_card_links(html_content))
  return all_category_links


def webDriverWait_test(driver,URL):
  driver.get(URL)

  start_time = time.time()

  try:
    WebDriverWait(driver, 6).until(
      EC.presence_of_element_located((By.CSS_SELECTOR, "a[href*='/product/']"))
    )
  except:
    print("СТРАНИЦА ПРОПУЩЕНА. Часть ссылок потеряна")

  end_time = time.time()
  execution_time = end_time - start_time
  return execution_time



# driver = browser_connection()
# print("Открыли ситилинк")

# try:
  # start_time = time.time()
  # driver = browser_connection()

  # driver.get('https://www.dns-shop.ru/product/104767799cdfd582/processor-amd-ryzen-7-9800x3d-oem')
  #
  # driver.implicitly_wait(5)
  #
  # errors = [NoSuchElementException]
  # WebDriverWait(driver, timeout=2, poll_frequency=.2, ignored_exceptions=errors).until()
  #
  # driver.find_element(By.XPATH, "//*[contains(text(), 'Все характеристики')]").click()
  #
  # html = driver.execute_script("return document.documentElement.outerHTML")
  #
  # soup = BeautifulSoup(html, 'html.parser')
  #
  # elems = soup.find_all('div', class_='product-characteristics__group')
  # print(len(elems))



  #ТЕСТ ПАРСИНГА КАРТОЧКИ
  # URLs = ['https://www.dns-shop.ru/product/96054164afeaed20/processor-amd-ryzen-7-5700x-oem/',
  #          'https://www.dns-shop.ru/product/6d7a8c58afebed20/processor-amd-ryzen-5-5600-oem/',
  #          'https://www.dns-shop.ru/product/3ecad0b7a46fed20/processor-amd-ryzen-7-7800x3d-oem/',
  #          'https://www.dns-shop.ru/product/104767799cdfd582/processor-amd-ryzen-7-9800x3d-oem/',
  #          'https://www.dns-shop.ru/product/d4bde9994d11ed20/processor-amd-ryzen-5-7500f-oem/',
  #          'https://www.dns-shop.ru/product/11bdd2d9b1d9002c/processor-amd-ryzen-5-5600x-oem/',
  #          'https://www.dns-shop.ru/product/0a2114a7fcc9ed20/processor-intel-core-i5-12400f-oem/',
  #          'https://www.dns-shop.ru/product/de177556e959ed20/processor-amd-ryzen-7-7700-oem/',
  #          'https://www.dns-shop.ru/product/2779e1d6afeced20/processor-amd-ryzen-5-5500-oem/',
  #          'https://www.dns-shop.ru/product/ebd4f363fcc7ed20/processor-intel-core-i3-12100-oem/',
  #          'https://www.dns-shop.ru/product/d3c6a3f806feed20/processor-intel-core-i5-12400-oem/',
  #          'https://www.dns-shop.ru/product/2791553c24a5d582/processor-amd-ryzen-7-9700x-oem/',
  #          'https://www.dns-shop.ru/product/61d281e916f9ed20/processor-amd-ryzen-5-5600x-oem/']
  #
  # for URL in URLs:
  #   specs = get_product_characteristics(driver, URL)
  #   print(f"Характеристик: {len(specs)}")


  #ТЕСТ ССЫЛОК
  # print("Открыли Ситилинк")
  # link_mas = category_link_parser(driver,"https://www.citilink.ru/catalog/processory/")
  # for i in link_mas:
  #   print(i)
  # print(len(link_mas))
  # print(link_mas)


  #ПОЛУЧЕНИЕ HTML
  # driver.get("https://www.dns-shop.ru/catalog/17a899cd16404e77/processory/?p=3")
  # try:
  #   WebDriverWait(driver, 6).until(
  #     EC.presence_of_element_located((By.CSS_SELECTOR, "a[href*='/product/']"))
  #   )
  # except:
  #   print("СТРАНИЦА ПРОПУЩЕНА. Часть ссылок потеряна")
  #
  # html_content = driver.execute_script("return document.documentElement.outerHTML")


  # end_time = time.time()
  # execution_time = end_time - start_time
  # print(f"Время выполнения: {execution_time:.5f} секунд")
# except Exception as e:
#   print("Произошла критическая ошибка:", e)
# finally:
#   if driver:
#     driver.quit()


# base_url="https://technical.city/ru/gpu/"
# URL = base_url
# name = "Видеокарта Gigabyte NVIDIA GeForce RTX 3060 GV-N3060GAMING OC-12GD 2.0 12ГБ GDDR6"
# mas = name.split(' ')
# for i in range(3, len(mas), 1):
#   URL +=
#
# print(mas)



