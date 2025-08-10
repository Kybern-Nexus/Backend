
# Gemini Context for Martsplaza Backend

This document provides a summary of the Martsplaza Backend project to give Gemini context for future development and maintenance tasks.

## Project Overview

The Martsplaza Backend is a Python-based RESTful API for an e-commerce platform. It serves as the backbone for a multi-vendor marketplace, providing functionalities for managing products, users, stores, shopping carts, orders, payments, and negotiations.

## Key Technologies and Libraries

*   **Backend Framework:** [FastAPI](https://fastapi.tiangolo.com/)
*   **Programming Language:** [Python](https://www.python.org/)
*   **Database:** [PostgreSQL](https://www.postgresql.org/)
*   **ORM:** [SQLAlchemy](https://www.sqlalchemy.org/)
*   **Database Migrations:** [Alembic](https://alembic.sqlalchemy.org/en/latest/)
*   **Authentication:** JWT-based authentication and [Supabase](https://supabase.io/) for user management.
*   **Caching:** [Redis](https://redis.io/)
*   **Monitoring:** [Prometheus](https://prometheus.io/)
*   **Testing:** [pytest](https://docs.pytest.org/en/stable/)
*   **Deployment:** [Docker](https://www.docker.com/), [Fly.io](https://fly.io/)

## Project Structure

The project follows a modular architecture, with a clear separation of concerns:

*   `main.py`: The main entry point of the application.
*   `api/v1/`: The primary versioned API module.
    *   `app/`: Contains the core application logic.
        *   `managers/`: Business logic for different domains (products, orders, etc.).
        *   `models/`: SQLAlchemy database models.
        *   `resources/`: FastAPI endpoint definitions.
        *   `schemas/`: Pydantic schemas for data validation.
        *   `router/`: API routing configuration.
    *   `database/`: Database connection and migration scripts.
    *   `tests/`: Test suite for the application.
    *   `utils/`: Utility functions and helper classes.
*   `requirements.txt`: A list of all the python dependencies.
*   `Dockerfile`: Used to build the application's Docker image.
*   `fly.toml`: Configuration file for deploying to Fly.io.

## How to Run the Application

1.  Install the required dependencies:
    ```bash
    pip install -r requirements.txt
    ```
2.  Set up the necessary environment variables (refer to `.env.sample`).
3.  Run the database migrations:
    ```bash
    alembic upgrade head
    ```
4.  Start the application:
    ```bash
    uvicorn main:app --reload
    ```

## How to Run Tests

```bash
pytest
```
