FROM python:3.12-slim

# tesseract-ocr is needed at runtime for scanned-PDF OCR (see
# app/ingestion/parser.py); libgl/glib are common transitive needs for
# PyMuPDF rendering. Keep this layer cached by installing system deps
# before copying application code.
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Data dir is mounted as a volume in docker-compose for persistence
# across container restarts (chroma_db, audit log) -- see compose file.
RUN mkdir -p /data

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
