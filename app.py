import os
import logging
import asyncio
import json
from typing import List, Optional
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, BackgroundTasks, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import pandas as pd

# Импорт функций скрапинга
from scraper import scrape_linkedin_jobs, setup_driver

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('api.log')
    ]
)

app = FastAPI(
    title="LinkedIn Job Scraper API",
    description="API для скрапинга вакансий с LinkedIn",
    version="1.0.0"
)

# Настройка CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Модели Pydantic
class JobRequest(BaseModel):
    job_title: str
    location: str
    pages: Optional[int] = 1
    max_jobs: Optional[int] = 20

class JobResponse(BaseModel):
    id: str
    title: str
    company: str
    location: str
    link: str
    description: Optional[str] = None
    scraped_at: str

class ScrapeStatus(BaseModel):
    task_id: str
    status: str
    message: str
    progress: int
    total_jobs: Optional[int] = 0
    scraped_jobs: Optional[int] = 0

# Хранилище для задач
tasks = {}
DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)

@app.on_event("startup")
async def startup_event():
    """Инициализация при запуске"""
    logging.info("Starting LinkedIn Scraper API...")

@app.get("/")
async def root():
    """Корневой эндпоинт"""
    return {
        "message": "LinkedIn Job Scraper API",
        "version": "1.0.0",
        "endpoints": {
            "scrape": "POST /scrape",
            "status": "GET /status/{task_id}",
            "download": "GET /download/{task_id}",
            "recent": "GET /recent"
        }
    }

@app.post("/scrape", response_model=ScrapeStatus)
async def start_scrape(
    request: JobRequest,
    background_tasks: BackgroundTasks
):
    """
    Запуск задачи скрапинга вакансий
    """
    task_id = f"task_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{hash(str(request.dict()))}"
    
    tasks[task_id] = {
        "status": "pending",
        "message": "Задача создана",
        "progress": 0,
        "total_jobs": 0,
        "scraped_jobs": 0,
        "request": request.dict(),
        "started_at": datetime.now().isoformat(),
        "data_file": None
    }
    
    # Запуск задачи в фоне
    background_tasks.add_task(
        run_scraping_task,
        task_id,
        request.job_title,
        request.location,
        request.pages,
        request.max_jobs
    )
    
    return ScrapeStatus(
        task_id=task_id,
        status="started",
        message="Скрапинг запущен",
        progress=0
    )

async def run_scraping_task(
    task_id: str,
    job_title: str,
    location: str,
    pages: int,
    max_jobs: int
):
    """Фоновая задача скрапинга"""
    try:
        tasks[task_id]["status"] = "running"
        tasks[task_id]["message"] = "Начинаем скрапинг..."
        tasks[task_id]["progress"] = 10
        
        # Запуск скрапинга
        jobs = scrape_linkedin_jobs(
            job_title=job_title,
            location=location,
            pages=pages,
            max_jobs=max_jobs
        )
        
        tasks[task_id]["progress"] = 80
        tasks[task_id]["scraped_jobs"] = len(jobs)
        tasks[task_id]["message"] = f"Найдено {len(jobs)} вакансий. Сохранение..."
        
        # Сохранение данных
        filename = DATA_DIR / f"{task_id}.json"
        data = []
        
        for idx, job in enumerate(jobs):
            job_data = {
                "id": f"{task_id}_{idx}",
                "title": job.get("title", ""),
                "company": job.get("company", ""),
                "location": job.get("location", ""),
                "link": job.get("link", ""),
                "description": job.get("description", ""),
                "scraped_at": datetime.now().isoformat()
            }
            data.append(job_data)
        
        # Сохраняем в JSON
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        
        # Также сохраняем в CSV
        csv_filename = DATA_DIR / f"{task_id}.csv"
        df = pd.DataFrame(data)
        df.to_csv(csv_filename, index=False, encoding='utf-8')
        
        tasks[task_id]["data_file"] = str(filename)
        tasks[task_id]["status"] = "completed"
        tasks[task_id]["message"] = f"Скрапинг завершен. Найдено {len(jobs)} вакансий."
        tasks[task_id]["progress"] = 100
        tasks[task_id]["completed_at"] = datetime.now().isoformat()
        
        logging.info(f"Task {task_id} completed with {len(jobs)} jobs")
        
    except Exception as e:
        tasks[task_id]["status"] = "failed"
        tasks[task_id]["message"] = f"Ошибка при скрапинге: {str(e)}"
        tasks[task_id]["progress"] = 0
        tasks[task_id]["failed_at"] = datetime.now().isoformat()
        logging.error(f"Task {task_id} failed: {e}")

@app.get("/status/{task_id}", response_model=ScrapeStatus)
async def get_status(task_id: str):
    """
    Получение статуса задачи скрапинга
    """
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    
    task = tasks[task_id]
    return ScrapeStatus(
        task_id=task_id,
        status=task["status"],
        message=task["message"],
        progress=task["progress"],
        total_jobs=task.get("total_jobs", 0),
        scraped_jobs=task.get("scraped_jobs", 0)
    )

@app.get("/download/{task_id}")
async def download_results(task_id: str, format: str = "json"):
    """
    Скачивание результатов скрапинга
    """
    if task_id not in tasks:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    
    if tasks[task_id]["status"] != "completed":
        raise HTTPException(status_code=400, detail="Задача еще не завершена")
    
    filename = tasks[task_id]["data_file"]
    if not filename or not os.path.exists(filename):
        raise HTTPException(status_code=404, detail="Файл с результатами не найден")
    
    if format == "csv":
        csv_file = filename.replace(".json", ".csv")
        if os.path.exists(csv_file):
            return FileResponse(
                csv_file,
                media_type="text/csv",
                filename=f"linkedin_jobs_{task_id}.csv"
            )
    
    return FileResponse(
        filename,
        media_type="application/json",
        filename=f"linkedin_jobs_{task_id}.json"
    )

@app.get("/recent")
async def get_recent_tasks(limit: int = Query(10, ge=1, le=50)):
    """
    Получение списка последних задач
    """
    recent_tasks = []
    for task_id, task in list(tasks.items())[-limit:]:
        recent_tasks.append({
            "task_id": task_id,
            "status": task["status"],
            "message": task["message"],
            "progress": task["progress"],
            "scraped_jobs": task.get("scraped_jobs", 0),
            "started_at": task.get("started_at"),
            "completed_at": task.get("completed_at")
        })
    
    return {"tasks": recent_tasks}

@app.get("/health")
async def health_check():
    """
    Проверка здоровья API
    """
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "active_tasks": len([t for t in tasks.values() if t["status"] == "running"])
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", 8000)),
        reload=os.getenv("ENVIRONMENT") == "development"
    )