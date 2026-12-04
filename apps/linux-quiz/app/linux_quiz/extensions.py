from flask_limiter import Limiter
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

db = SQLAlchemy()
migrate = Migrate()
csrf = CSRFProtect()


def _client_ip() -> str:
    # Imported here to avoid a cycle: security reads the app config.
    from linux_quiz.security import client_ip

    return client_ip()


limiter = Limiter(key_func=_client_ip)
