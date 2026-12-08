FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir grpcio==1.68.1 grpcio-tools==1.68.1
COPY proto/bank.proto /app/bank.proto
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. bank.proto
COPY backend.py /app/backend.py
CMD ["python", "/app/backend.py"]
