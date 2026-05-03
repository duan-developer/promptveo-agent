"""Entry point for running the Flask application."""
import os
import sys
from getpass import getpass
from dotenv import load_dotenv


def safe_print(message):
    """Print text without crashing on Windows consoles using non-UTF8 encodings."""
    try:
        print(message)
    except UnicodeEncodeError:
        fallback = message.encode(sys.stdout.encoding or 'utf-8', errors='replace').decode(
            sys.stdout.encoding or 'utf-8',
            errors='replace'
        )
        print(fallback)

dotenv_path = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(dotenv_path):
    load_dotenv(dotenv_path)
    safe_print(f"* Loaded .env file from: {dotenv_path}")
else:
    safe_print(f"* Warning: .env file not found at: {dotenv_path}")

from app import create_app, db
from app.models import User, Prompt, Video

gemini_key = os.environ.get('GEMINI_API_KEY')
if gemini_key:
    print(f"* GEMINI_API_KEY configured: {gemini_key[:10]}...{gemini_key[-4:]}")
else:
    print("* ERROR: GEMINI_API_KEY not found in environment variables!")

database_url = os.environ.get('DATABASE_URL')
if database_url:
    print(f"* DATABASE_URL configured")
else:
    print("* ERROR: DATABASE_URL not found in environment variables!")

config_name = os.environ.get('FLASK_ENV', 'development')
app = create_app(config_name)

@app.shell_context_processor
def make_shell_context():
    """Make database and models available in Flask shell."""
    return {
        'db': db,
        'User': User,
        'Prompt': Prompt,
        'Video': Video
    }


@app.cli.command()
def init_db():
    """Initialize the database by creating all tables.
    
    For production, use Flask-Migrate instead.
    """
    db.create_all()
    print('* Database tables created successfully!')
    print('Database URI:', app.config['SQLALCHEMY_DATABASE_URI'])


@app.cli.command()
def drop_db():
    """Drop all database tables. WARNING: This deletes all data."""
    if input('* Are you sure you want to drop all tables? (yes/no): ').lower() == 'yes':
        db.drop_all()
        print('* Database tables dropped successfully!')
    else:
        print('Operation cancelled.')


@app.cli.command()
def create_admin():
    """Create an admin user."""
    username = input('Enter admin username (default: admin): ') or 'admin'
    email = input('Enter admin email (default: admin@example.com): ') or 'admin@example.com'
    default_password = os.environ.get('ADMIN_PASSWORD', 'Tranduan2004@')
    password = getpass('Enter admin password (leave blank to use configured default): ') or default_password
    
    existing_user = User.query.filter_by(username=username).first()
    if existing_user:
        print(f'* ERROR: User "{username}" already exists!')
        return

    existing_email = User.query.filter_by(email=email).first()
    if existing_email:
        print(f'* ERROR: Email "{email}" is already in use!')
        return
    
    admin = User(
        username=username,
        email=email,
        is_admin=True,
        is_locked=False
    )

    admin.set_password(password)
    db.session.add(admin)
    db.session.commit()
    
    print(f'* Admin user created successfully!')
    print(f'Username: {username}')
    print(f'Email: {email}')
    print(f'Role: admin (is_admin={admin.is_admin})')
    print(f'Locked: {admin.is_locked}')
    print('Password: [hidden]')


@app.cli.command()
def seed_db():
    """Seed database with sample data for testing."""
    from werkzeug.security import generate_password_hash
    
    print('Seeding database with sample data...')
    
    users = [
        User(username='john_doe', email='john@example.com', password=generate_password_hash('password123')),
        User(username='jane_smith', email='jane@example.com', password=generate_password_hash('password123')),
    ]
    
    for user in users:
        existing = User.query.filter_by(username=user.username).first()
        if not existing:
            db.session.add(user)
    
    db.session.commit()
    
    user1 = User.query.filter_by(username='john_doe').first()
    if user1:
        prompts = [
            Prompt(
                user_id=user1.id,
                original_prompt='A beautiful sunset over the ocean',
                optimized_prompt='Cinematic wide shot of vibrant sunset over calm ocean, golden hour lighting, '
                                'warm color palette, subtle camera drift, 4K quality',
                suggestions=['Add camera movement', 'Specify lighting conditions', 'Include color grading']
            ),
            Prompt(
                user_id=user1.id,
                original_prompt='Person working on laptop',
                optimized_prompt='Medium shot of professional person working on laptop in modern office, '
                                'natural window lighting, shallow depth of field, clean minimal background',
                suggestions=['Specify environment', 'Add lighting details', 'Define shot type']
            )
        ]
        
        for prompt in prompts:
            db.session.add(prompt)
    
    db.session.commit()
    
    print('✓ Database seeded successfully!')
    print(f'Created {len(users)} users and sample prompts')


if __name__ == '__main__':
    """Run the Flask development server."""
    PORT = int(os.environ.get('PORT', 5000))
    DEBUG = os.environ.get('DEBUG', config_name == 'development')
    HOST = os.environ.get('HOST', '0.0.0.0')
    
    if isinstance(DEBUG, str):
        DEBUG = DEBUG.lower() in ('true', '1', 'yes')
    
    safe_print('=' * 60)
    safe_print(f'Starting Flask Application')
    safe_print(f'Environment: {config_name}')
    safe_print(f'Debug Mode: {DEBUG}')
    safe_print(f'Server: http://{HOST}:{PORT}')
    safe_print('=' * 60)
    
    app.run(host=HOST, port=PORT, debug=DEBUG)

