FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
ARG DEVICE=cpu
WORKDIR /opt/atlas
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
RUN if [ "$DEVICE" = gpu ]; then ort='onnxruntime-gpu[cuda,cudnn]==1.21.1'; else ort='onnxruntime==1.21.1'; fi && \
    pip install --no-cache-dir "$ort" 'numpy>=1.26,<2.3' 'opencv-python-headless>=4.10,<5' 'requests>=2.31,<3' 'scipy>=1.11,<2'
COPY *.py *.json yolo11n.onnx rect512.onnx line256.onnx LICENSE ./
COPY site/dist ./site/dist
USER 1000:1000
ENTRYPOINT ["python","monitor.py"]
