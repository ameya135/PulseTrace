-- Run on first ClickHouse container start (docker-entrypoint-initdb.d).
CREATE DATABASE IF NOT EXISTS pulsetrace;
