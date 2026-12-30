SELECT 'CREATE DATABASE jiumai_test'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'jiumai_test')\gexec
