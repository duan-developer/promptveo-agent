"""Marshmallow schemas for data validation and serialization."""
from marshmallow import Schema, fields, validate, validates, ValidationError, pre_load
from app import ma
from app.models import User, Prompt, Video


class UserSignupSchema(Schema):
    """Schema for user signup with password validation."""
    
    username = fields.String(
        required=True,
        validate=validate.Length(min=3, max=50),
        error_messages={'required': 'Username is required.'}
    )
    email = fields.Email(
        required=True,
        error_messages={'required': 'Email is required.', 'invalid': 'Invalid email format.'}
    )
    password = fields.String(
        required=True,
        validate=validate.Length(min=6, max=100),
        error_messages={'required': 'Password is required.'}
    )
    
    @pre_load
    def process_input(self, data, **kwargs):
        """Pre-process input data."""
        if 'username' in data:
            data['username'] = data['username'].strip()
        if 'email' in data:
            data['email'] = data['email'].strip().lower()
        return data
    
    @validates('username')
    def validate_username(self, value):
        """Validate username format."""
        if not value.replace('_', '').replace('-', '').isalnum():
            raise ValidationError('Username can only contain letters, numbers, hyphens, and underscores.')


class UserLoginSchema(Schema):
    """Schema for user login."""
    
    username = fields.String(required=True, error_messages={'required': 'Username or email is required.'})
    password = fields.String(required=True, error_messages={'required': 'Password is required.'})
    
    @pre_load
    def process_input(self, data, **kwargs):
        """Pre-process input data."""
        if 'username' in data:
            data['username'] = data['username'].strip()
        return data


class UserSchema(ma.SQLAlchemyAutoSchema):
    """Schema for User model validation and serialization (output only)."""
    
    class Meta:
        model = User
        load_instance = False
        exclude = ('password',)
    
    # Field definitions
    id = fields.Integer(dump_only=True)
    username = fields.String()
    email = fields.Email()
    created_at = fields.DateTime(dump_only=True)


class PromptSchema(ma.SQLAlchemyAutoSchema):
    """Schema for Prompt model validation and serialization."""
    
    class Meta:
        model = Prompt
        load_instance = False
        include_fk = True
    
    # Field definitions
    id = fields.Integer(dump_only=True)
    user_id = fields.Integer(dump_only=True)
    original_prompt = fields.String(
        required=True,
        validate=validate.Length(min=1, max=5000),
        error_messages={'required': 'Original prompt is required.'}
    )
    optimized_prompt = fields.String(allow_none=True)
    structured_prompt = fields.Dict(allow_none=True)
    negative_prompt = fields.String(allow_none=True)
    suggestions = fields.List(fields.String(), allow_none=True)
    source_type = fields.String(allow_none=True, dump_only=True)
    created_at = fields.DateTime(dump_only=True)
    updated_at = fields.DateTime(dump_only=True)
    
    # Nested user information
    user = fields.Nested('UserSchema', dump_only=True, exclude=('password',))
    
    @pre_load
    def process_input(self, data, **kwargs):
        """Pre-process input data."""
        # Strip whitespace from prompts
        if 'original_prompt' in data:
            data['original_prompt'] = data['original_prompt'].strip()
        if 'optimized_prompt' in data and data['optimized_prompt']:
            data['optimized_prompt'] = data['optimized_prompt'].strip()
        return data
    
    @validates('original_prompt')
    def validate_original_prompt(self, value):
        """Validate original prompt is not empty."""
        if not value or len(value.strip()) == 0:
            raise ValidationError('Original prompt cannot be empty.')
    
    @validates('suggestions')
    def validate_suggestions(self, value):
        """Validate suggestions list format."""
        if value is not None:
            if not isinstance(value, list):
                raise ValidationError('Suggestions must be a list.')
            if len(value) > 20:
                raise ValidationError('Maximum 20 suggestions allowed.')


class VideoSchema(ma.SQLAlchemyAutoSchema):
    """Schema for Video model validation and serialization.

    Duration is intentionally locked to '6s' — only Seedance 1.0 Pro via
    Leonardo is supported, and 6 s is the sole permitted duration for cost control.
    """

    class Meta:
        model = Video
        load_instance = False
        include_fk = True

    # Field definitions
    id = fields.Integer(dump_only=True)
    user_id = fields.Integer(dump_only=True)
    prompt_id = fields.Integer(allow_none=True)
    video_url = fields.String(allow_none=True)
    thumbnail_url = fields.String(allow_none=True, dump_only=True)
    aspect_ratio = fields.String(
        validate=validate.OneOf(['16:9', '9:16', '1:1', '4:3']),
        missing='16:9'
    )
    # Duration is locked to 6s — any other value will fail route-level validation.
    duration = fields.String(
        validate=validate.OneOf(['6s']),
        missing='6s'
    )
    # Resolution is locked to 720p for cost control and backend consistency.
    resolution = fields.String(
        validate=validate.OneOf(['720p']),
        missing='720p'
    )
    generate_audio = fields.Boolean(missing=False)
    status = fields.String(
        validate=validate.OneOf(['pending', 'processing', 'completed', 'failed']),
        dump_only=True
    )
    # Provider / model tracking fields (read-only — set by the service layer)
    provider = fields.String(dump_only=True)
    model_name = fields.String(dump_only=True)
    provider_request_id = fields.String(allow_none=True, dump_only=True)
    error_message = fields.String(allow_none=True, dump_only=True)
    created_at = fields.DateTime(dump_only=True)

    # Nested relationships
    user = fields.Nested('UserSchema', dump_only=True, exclude=('password',))
    prompt = fields.Nested('PromptSchema', dump_only=True, exclude=('user',))

    @pre_load
    def process_input(self, data, **kwargs):
        """Pre-process input data, enforce defaults."""
        if 'aspect_ratio' not in data:
            data['aspect_ratio'] = '16:9'
        if 'resolution' not in data:
            data['resolution'] = '720p'
        if 'generate_audio' not in data:
            data['generate_audio'] = False
        # Duration is always forced to 6s — overwrite any incoming value.
        data['duration'] = '6s'
        return data

    @validates('aspect_ratio')
    def validate_aspect_ratio(self, value):
        """Validate aspect ratio format."""
        valid_ratios = ['16:9', '9:16', '1:1', '4:3']
        if value not in valid_ratios:
            raise ValidationError(
                f'Aspect ratio must be one of: {", ".join(valid_ratios)}'
            )


user_schema = UserSchema()
user_signup_schema = UserSignupSchema()
user_login_schema = UserLoginSchema()
prompt_schema = PromptSchema()
prompts_schema = PromptSchema(many=True)
video_schema = VideoSchema()
videos_schema = VideoSchema(many=True)
