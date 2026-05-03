"""Configuration settings for different environments."""
import os
from datetime import timedelta


class Config:
    """Base configuration class with common settings."""

    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')

    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_RECORD_QUERIES = True
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_pre_ping': True,
        'pool_recycle': 300,
    }

    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY', SECRET_KEY)
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=int(os.environ.get('JWT_ACCESS_TOKEN_EXPIRES_HOURS', 1)))
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=int(os.environ.get('JWT_REFRESH_TOKEN_EXPIRES_DAYS', 30)))
    JWT_TOKEN_LOCATION = ['headers', 'cookies']
    JWT_HEADER_NAME = 'Authorization'
    JWT_HEADER_TYPE = 'Bearer'

    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max file size

    GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY')
    LEONARDO_API_KEY = os.environ.get('LEONARDO_API_KEY')

    CORS_ORIGINS = os.environ.get('CORS_ORIGINS', '*').split(',')
    CORS_ALLOW_HEADERS = ['Content-Type', 'Authorization']
    CORS_METHODS = ['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS']

    LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO')

    ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')
    ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL', 'admin@example.com')
    ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', 'Tranduan2004@')
    
    @staticmethod
    def init_app(app):
        """Initialize application with this config."""
        database_url = app.config.get('SQLALCHEMY_DATABASE_URI')

        if not database_url:
            raise ValueError('DATABASE_URL is required and must be a PostgreSQL URL')

        if database_url.startswith('postgres://'):
            database_url = database_url.replace('postgres://', 'postgresql://', 1)
            app.config['SQLALCHEMY_DATABASE_URI'] = database_url

        if not database_url.startswith('postgresql://'):
            raise ValueError('Only PostgreSQL is supported. DATABASE_URL must start with postgresql://')


class DevelopmentConfig(Config):
    """Development environment configuration."""

    DEBUG = True
    TESTING = False

    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL')
    SQLALCHEMY_ECHO = True
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=24)
    
    @staticmethod
    def init_app(app):
        """Initialize development app."""
        Config.init_app(app)
        print(f"Running in DEVELOPMENT mode")
        print(f"Database: PostgreSQL")


class ProductionConfig(Config):
    """Production environment configuration."""

    DEBUG = False
    TESTING = False

    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL')
    JWT_COOKIE_SECURE = True
    JWT_COOKIE_CSRF_PROTECT = True
    SQLALCHEMY_ECHO = False
    
    @classmethod
    def init_app(cls, app):
        """Initialize production app with validation."""
        Config.init_app(app)
        
        # Validate required environment variables
        required_vars = {
            'DATABASE_URL': cls.SQLALCHEMY_DATABASE_URI,
            'SECRET_KEY': cls.SECRET_KEY,
            'JWT_SECRET_KEY': cls.JWT_SECRET_KEY,
            'GEMINI_API_KEY': cls.GEMINI_API_KEY,
            'LEONARDO_API_KEY': cls.LEONARDO_API_KEY,
        }
        
        missing_vars = [var for var, value in required_vars.items() if not value]
        if missing_vars:
            raise ValueError(
                f"Missing required environment variables: {', '.join(missing_vars)}"
            )
        
        # Setup production logging
        import logging
        from logging import StreamHandler
        
        stream_handler = StreamHandler()
        stream_handler.setLevel(logging.INFO)
        app.logger.addHandler(stream_handler)
        app.logger.setLevel(logging.INFO)
        app.logger.info('Production configuration loaded')


# Configuration dictionary
config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
