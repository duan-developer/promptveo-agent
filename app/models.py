"""Database models for the application."""
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from app import db


class User(db.Model):
    """User model for authentication and user management."""
    
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    is_locked = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationships
    prompts = db.relationship('Prompt', backref='user', lazy='dynamic', cascade='all, delete-orphan')
    videos = db.relationship('Video', backref='user', lazy='dynamic', cascade='all, delete-orphan')
    
    @property
    def password_hash(self):
        """Prevent password from being accessed."""
        raise AttributeError('password is not a readable attribute')
    
    @password_hash.setter
    def password_hash(self, password):
        """Set password to a hashed password."""
        self.password = generate_password_hash(password)
    
    def verify_password(self, password):
        """Check if hashed password matches actual password.
        
        Args:
            password: Plain text password to verify
            
        Returns:
            Boolean indicating if password matches
        """
        return check_password_hash(self.password, password)
    
    def set_password(self, password):
        """Hash and set the user's password.
        
        Args:
            password: Plain text password to hash and store
        """
        self.password = generate_password_hash(password)
    
    def __repr__(self):
        return f'<User {self.username}>'
    
    def get_stats(self):
        """Get user statistics.
        
        Returns:
            Dictionary with user's stats
        """
        total_prompts = self.prompts.count()
        total_videos = self.videos.count()
        processing_videos = self.videos.filter_by(status='processing').count()
        completed_videos = self.videos.filter_by(status='completed').count()
        failed_videos = self.videos.filter_by(status='failed').count()
        
        return {
            'total_prompts': total_prompts,
            'total_videos': total_videos,
            'processing_videos': processing_videos,
            'completed_videos': completed_videos,
            'failed_videos': failed_videos
        }
    
    def to_dict(self, include_admin=False):
        """Convert user object to dictionary."""
        data = {
            'id': self.id,
            'username': self.username,
            'email': self.email,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }
        if include_admin:
            data['is_admin'] = self.is_admin
            data['is_locked'] = self.is_locked
        return data


class Prompt(db.Model):
    """Prompt model for storing original and optimized prompts."""
    
    __tablename__ = 'prompts'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    original_prompt = db.Column(db.Text, nullable=False)
    optimized_prompt = db.Column(db.Text)
    structured_prompt = db.Column(db.JSON, default=dict)
    negative_prompt = db.Column(db.Text)
    suggestions = db.Column(db.JSON, default=list)  # List of improvement suggestions
    # source_type distinguishes prompts created from the text/editor workflow ('text')
    # from stubs automatically created by the video generation flow ('video').
    # nullable=True preserves legacy rows created before source typing was added.
    source_type = db.Column(db.String(20), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    videos = db.relationship('Video', backref='prompt', lazy='dynamic', cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<Prompt {self.id} by User {self.user_id}>'
    
    def to_dict(self):
        """Convert prompt object to dictionary."""
        return {
            'id': self.id,
            'user_id': self.user_id,
            'original_prompt': self.original_prompt,
            'optimized_prompt': self.optimized_prompt,
            'structured_prompt': self.structured_prompt if self.structured_prompt else {},
            'negative_prompt': self.negative_prompt,
            'suggestions': self.suggestions if self.suggestions else [],
            'source_type': self.source_type,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class Video(db.Model):
    """Video model for storing generated video information."""
    
    __tablename__ = 'videos'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    prompt_id = db.Column(db.Integer, db.ForeignKey('prompts.id'), nullable=True, index=True)
    video_url = db.Column(db.String(500))
    thumbnail_url = db.Column(db.String(500), nullable=True)
    aspect_ratio = db.Column(db.String(20), default='16:9')  # e.g., "16:9", "9:16", "1:1"
    duration = db.Column(db.String(10), default='6s')  # always "6s" for Leonardo / Seedance
    resolution = db.Column(db.String(20), default='720p')  # e.g., "720p", "1080p"
    generate_audio = db.Column(db.Boolean, default=False)
    status = db.Column(db.String(20), default='pending')  # pending, processing, completed, failed
    # Provider tracking fields
    provider = db.Column(db.String(50), default='leonardo')
    model_name = db.Column(db.String(100), default='seedance-1.0-pro')
    provider_request_id = db.Column(db.String(255), nullable=True)  # Leonardo generationId
    error_message = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    
    def __repr__(self):
        return f'<Video {self.id} - Status: {self.status}>'
    
    def to_dict(self):
        """Convert video object to dictionary."""
        return {
            'id': self.id,
            'user_id': self.user_id,
            'prompt_id': self.prompt_id,
            'video_url': self.video_url,
            'thumbnail_url': self.thumbnail_url,
            'aspect_ratio': self.aspect_ratio,
            'duration': self.duration,
            'resolution': self.resolution,
            'generate_audio': self.generate_audio,
            'status': self.status,
            'provider': self.provider,
            'model_name': self.model_name,
            'provider_request_id': self.provider_request_id,
            'error_message': self.error_message,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }
