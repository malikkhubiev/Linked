import logging
import random
import time
from typing import List, Optional
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from bs4 import BeautifulSoup
from urllib.parse import quote

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

def setup_driver():
    """Настройка Chrome драйвера для Render.com"""
    chrome_options = Options()
    
    # Настройки для Render.com
    chrome_options.add_argument('--headless')
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--disable-gpu')
    chrome_options.add_argument('--window-size=1920,1080')
    
    # Настройки для обхода обнаружения
    chrome_options.add_argument('--disable-blink-features=AutomationControlled')
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option('useAutomationExtension', False)
    
    # User-Agent
    chrome_options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
    
    try:
        # Для Render.com используем ChromeDriverManager
        from webdriver_manager.chrome import ChromeDriverManager
        from webdriver_manager.core.os_manager import ChromeType
        
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=chrome_options)
        
        # Изменяем свойства браузера для обхода обнаружения
        driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        
        logging.info("Драйвер успешно настроен")
        return driver
        
    except Exception as e:
        logging.error(f"Ошибка при настройке драйвера: {e}")
        
        # Альтернативный вариант с chromedriver-binary
        try:
            import chromedriver_binary
            service = Service()
            driver = webdriver.Chrome(service=service, options=chrome_options)
            return driver
        except:
            # Последний вариант - предполагаем, что chromedriver установлен системно
            service = Service('/usr/local/bin/chromedriver')
            driver = webdriver.Chrome(service=service, options=chrome_options)
            return driver

def scrape_linkedin_jobs(
    job_title: str,
    location: str,
    pages: int = 1,
    max_jobs: int = 20
) -> List[dict]:
    """
    Скрапинг вакансий с LinkedIn
    
    Args:
        job_title: Название должности
        location: Местоположение
        pages: Количество страниц для скрапинга
        max_jobs: Максимальное количество вакансий
    
    Returns:
        Список словарей с информацией о вакансиях
    """
    driver = None
    jobs = []
    
    try:
        logging.info(f'Начинаем скрапинг вакансий "{job_title}" в "{location}"')
        
        driver = setup_driver()
        
        # Кодируем параметры для URL
        encoded_job_title = quote(job_title)
        encoded_location = quote(location)
        
        # URL для поиска
        url = f"https://www.linkedin.com/jobs/search/?keywords={encoded_job_title}&location={encoded_location}"
        logging.info(f"Переход по URL: {url}")
        
        driver.get(url)
        time.sleep(5)  # Ждем загрузки
        
        # Список для хранения ссылок на вакансии
        job_links = []
        
        # Собираем ссылки на вакансии
        for page in range(pages):
            logging.info(f"Обработка страницы {page + 1} из {pages}")
            
            # Прокрутка для загрузки всех вакансий
            last_height = driver.execute_script("return document.body.scrollHeight")
            
            while True:
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(random.uniform(2, 3))
                
                new_height = driver.execute_script("return document.body.scrollHeight")
                if new_height == last_height:
                    break
                last_height = new_height
            
            # Ищем все карточки вакансий
            try:
                job_cards = driver.find_elements(By.CSS_SELECTOR, "div.base-card, li.jobs-search-results__list-item")
                
                for card in job_cards:
                    try:
                        # Пытаемся найти ссылку
                        link_elem = card.find_element(By.CSS_SELECTOR, "a.base-card__full-link, a.job-card-container__link")
                        link = link_elem.get_attribute("href")
                        
                        if link and link not in job_links:
                            job_links.append(link)
                            
                            # Если набрали достаточно ссылок, выходим
                            if len(job_links) >= max_jobs:
                                break
                                
                    except NoSuchElementException:
                        continue
                
                if len(job_links) >= max_jobs:
                    break
                    
            except Exception as e:
                logging.warning(f"Ошибка при поиске карточек вакансий: {e}")
            
            # Пытаемся перейти на следующую страницу
            if page < pages - 1:
                try:
                    next_button = driver.find_element(By.CSS_SELECTOR, "button[aria-label='Next']")
                    if next_button.is_enabled():
                        next_button.click()
                        time.sleep(random.uniform(3, 5))
                    else:
                        break
                except:
                    break
        
        # Ограничиваем количество вакансий
        job_links = job_links[:max_jobs]
        logging.info(f"Найдено {len(job_links)} вакансий для детального скрапинга")
        
        # Собираем детальную информацию по каждой вакансии
        for idx, link in enumerate(job_links):
            try:
                logging.info(f"Обработка вакансии {idx + 1}/{len(job_links)}: {link}")
                
                driver.get(link)
                time.sleep(random.uniform(3, 5))
                
                # Парсим страницу
                soup = BeautifulSoup(driver.page_source, 'html.parser')
                
                # Извлекаем данные
                title = "Не указано"
                company = "Не указано"
                location_text = "Не указано"
                description = "Не указано"
                
                # Заголовок
                try:
                    title_elem = soup.find("h1", class_="top-card-layout__title")
                    if not title_elem:
                        title_elem = soup.find("h2", class_="top-card-layout__title")
                    if title_elem:
                        title = title_elem.text.strip()
                except:
                    pass
                
                # Компания
                try:
                    company_elem = soup.find("a", class_="topcard__org-name-link")
                    if not company_elem:
                        company_elem = soup.find("span", class_="topcard__flavor")
                    if company_elem:
                        company = company_elem.text.strip()
                except:
                    pass
                
                # Местоположение
                try:
                    location_elem = soup.find("span", class_="topcard__flavor--bullet")
                    if not location_elem:
                        location_elem = soup.find("span", class_="topcard__flavor topcard__flavor--bullet")
                    if location_elem:
                        location_text = location_elem.text.strip()
                except:
                    pass
                
                # Описание
                try:
                    description_elem = soup.find("div", class_="description__text")
                    if not description_elem:
                        description_elem = soup.find("div", class_="show-more-less-html__markup")
                    
                    if description_elem:
                        # Удаляем лишние пробелы и переносы строк
                        description = ' '.join(description_elem.text.split())
                        
                        # Обрезаем слишком длинные описания
                        if len(description) > 1000:
                            description = description[:1000] + "..."
                except:
                    pass
                
                # Добавляем вакансию в список
                jobs.append({
                    "title": title,
                    "company": company,
                    "location": location_text,
                    "link": link,
                    "description": description
                })
                
                logging.info(f"Успешно обработана: {title} в {company}")
                
            except Exception as e:
                logging.error(f"Ошибка при обработке вакансии {link}: {e}")
                continue
            
            # Пауза между запросами
            time.sleep(random.uniform(2, 4))
    
    except Exception as e:
        logging.error(f"Критическая ошибка при скрапинге: {e}")
    
    finally:
        if driver:
            driver.quit()
            logging.info("Драйвер закрыт")
    
    return jobs