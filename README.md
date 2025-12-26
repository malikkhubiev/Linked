# LinkedIn Job Scraper API

FastAPI приложение для скрапинга вакансий с LinkedIn.

## Развертывание на Render.com

1. Создайте новый Web Service на Render.com
2. Подключите ваш GitHub репозиторий
3. Настройки:
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn app:app --host 0.0.0.0 --port $PORT`
   - **Python Version**: 3.11

## Использование API

### 1. Запуск скрапинга
```bash
POST /scrape
Content-Type: application/json

{
    "job_title": "Data Analyst",
    "location": "United States",
    "pages": 1,
    "max_jobs": 10
}