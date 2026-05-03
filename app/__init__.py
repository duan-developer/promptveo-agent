"""Application factory for Flask app."""
from flask import Flask, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager
from flask_cors import CORS
from flask_migrate import Migrate
from flask_marshmallow import Marshmallow
from sqlalchemy import inspect, text
from config import config

# Initialize extensions as global objects
db = SQLAlchemy()
jwt = JWTManager()
cors = CORS()
migrate = Migrate()
ma = Marshmallow()


def create_app(config_name='development'):
    """Create and configure the Flask application using application factory pattern.
    
    Args:
        config_name: Configuration name (development, production, default)
        
    Returns:
        Flask application instance
    """
    # Create Flask application instance
    app = Flask(__name__)
    
    # Load configuration from config.py based on config_name parameter
    app.config.from_object(config[config_name])
    config[config_name].init_app(app)
    
    # Initialize all extensions with the app
    db.init_app(app)
    jwt.init_app(app)
    cors.init_app(app, 
                  origins=app.config['CORS_ORIGINS'],
                  allow_headers=app.config['CORS_ALLOW_HEADERS'],
                  methods=app.config['CORS_METHODS'])
    migrate.init_app(app, db)
    ma.init_app(app)
    
    # Register blueprints
    from app.routes.main import main_bp
    from app.routes.api import api_bp
    from app.routes.auth import auth_bp
    from app.routes.videos import videos_bp
    from app.routes.admin import admin_bp
    
    app.register_blueprint(main_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(videos_bp)
    app.register_blueprint(admin_bp)
    
    # Register error handlers
    register_error_handlers(app)
    
    # Create database tables if they don't exist
    with app.app_context():
        db.create_all()
        ensure_schema_compatibility()
        seed_admin_account(app)
    
    return app


def ensure_schema_compatibility():
    """Apply safe runtime schema fixes for legacy databases."""
    inspector = inspect(db.engine)
    
    # Check prompts table columns
    prompt_columns = {col['name'] for col in inspector.get_columns('prompts')}
    if 'source_type' not in prompt_columns:
        db.session.execute(text("ALTER TABLE prompts ADD COLUMN source_type VARCHAR(20)"))
        db.session.commit()
    if 'structured_prompt' not in prompt_columns:
        # Store structured prompt JSON payload from optimization results.
        db.session.execute(text("ALTER TABLE prompts ADD COLUMN structured_prompt JSON"))
        db.session.commit()
    if 'negative_prompt' not in prompt_columns:
        db.session.execute(text("ALTER TABLE prompts ADD COLUMN negative_prompt TEXT"))
        db.session.commit()

    # Check users table columns for admin fields
    user_columns = {col['name'] for col in inspector.get_columns('users')}
    if 'is_admin' not in user_columns:
        db.session.execute(text("ALTER TABLE users ADD COLUMN is_admin BOOLEAN DEFAULT FALSE NOT NULL"))
        db.session.commit()
    
    if 'is_locked' not in user_columns:
        db.session.execute(text("ALTER TABLE users ADD COLUMN is_locked BOOLEAN DEFAULT FALSE NOT NULL"))
        db.session.commit()

    table_names = set(inspector.get_table_names())
    if 'videos' in table_names:
        # Backfill legacy rows to keep dashboard separation stable.
        db.session.execute(text("""
            UPDATE prompts p
            SET source_type = 'video'
            WHERE (p.source_type IS NULL OR p.source_type = '')
              AND EXISTS (SELECT 1 FROM videos v WHERE v.prompt_id = p.id)
        """))
        db.session.execute(text("""
            UPDATE prompts
            SET source_type = 'text'
            WHERE source_type IS NULL OR source_type = ''
        """))
        db.session.commit()


def seed_admin_account(app):
    """Create default admin account if it doesn't exist.
    
    Only creates ONE admin account based on config.
    If an admin already exists, skips creation.
    
    Args:
        app: Flask application instance with config
    """
    from app.models import User
    import logging
    
    logger = logging.getLogger(__name__)
    
    try:
        # Get admin credentials from config
        admin_username = app.config.get('ADMIN_USERNAME', 'admin')
        admin_email = app.config.get('ADMIN_EMAIL', 'admin@example.com')
        admin_password = app.config.get('ADMIN_PASSWORD', 'Tranduan2004@')

        # Prefer synchronizing the configured admin account if it already exists.
        configured_user = User.query.filter(
            (User.username == admin_username) | (User.email == admin_email)
        ).first()

        admin_user = configured_user or User.query.filter_by(is_admin=True).order_by(User.id.asc()).first()

        if admin_user:
            admin_user.username = admin_username
            admin_user.email = admin_email
            admin_user.is_admin = True
            admin_user.is_locked = False

            if not admin_user.verify_password(admin_password):
                admin_user.set_password(admin_password)

            db.session.commit()
            logger.info(f"Admin account synchronized: {admin_username}")
            return

        # Create new admin account
        admin_user = User(
            username=admin_username,
            email=admin_email,
            is_admin=True,
            is_locked=False
        )

        admin_user.set_password(admin_password)
        db.session.add(admin_user)
        db.session.commit()

        logger.info(f"Admin account created successfully: {admin_username}")
        logger.info("Admin account is ready. Credentials are sourced from environment variables.")
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error creating admin account: {str(e)}")
        # Don't raise exception - app should continue even if admin creation fails


def register_error_handlers(app):
    """Register error handlers for the application.
    
    Args:
        app: Flask application instance
    """
    
    @app.errorhandler(404)
    def not_found_error(error):
        """Handle 404 Not Found errors."""
        return jsonify({
            'success': False,
            'error': 'Resource not found',
            'message': str(error)
        }), 404
    
    @app.errorhandler(500)
    def internal_error(error):
        """Handle 500 Internal Server errors."""
        db.session.rollback()
        return jsonify({
            'success': False,
            'error': 'Internal server error',
            'message': 'An unexpected error occurred'
        }), 500
    
    @app.errorhandler(400)
    def bad_request_error(error):
        """Handle 400 Bad Request errors."""
        return jsonify({
            'success': False,
            'error': 'Bad request',
            'message': str(error)
        }), 400
    
    @app.errorhandler(403)
    def forbidden_error(error):
        """Handle 403 Forbidden errors."""
        return jsonify({
            'success': False,
            'error': 'Forbidden',
            'message': 'You do not have permission to access this resource'
        }), 403
    
    @app.errorhandler(401)
    def unauthorized_error(error):
        """Handle 401 Unauthorized errors."""
        return jsonify({
            'success': False,
            'error': 'Unauthorized',
            'message': 'Authentication required'
        }), 401
    
    # JWT error handlers
    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        """Handle expired JWT tokens."""
        return jsonify({
            'success': False,
            'error': 'Token expired',
            'message': 'The token has expired. Please log in again.'
        }), 401
    
    @jwt.invalid_token_loader
    def invalid_token_callback(error):
        """Handle invalid JWT tokens."""
        return jsonify({
            'success': False,
            'error': 'Invalid token',
            'message': 'The token is invalid. Please log in again.'
        }), 422
    
    @jwt.unauthorized_loader
    def missing_token_callback(error):
        """Handle missing JWT tokens."""
        return jsonify({
            'success': False,
            'error': 'Missing token',
            'message': 'Authorization token is required. Please log in.'
        }), 401
    
    @jwt.revoked_token_loader
    def revoked_token_callback(jwt_header, jwt_payload):
        """Handle revoked JWT tokens."""
        return jsonify({
            'success': False,
            'error': 'Token revoked',
            'message': 'The token has been revoked. Please log in again.'
        }), 401
