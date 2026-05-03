"""Authentication routes blueprint with JWT authentication."""
from flask import Blueprint, request, jsonify
from flask_jwt_extended import (
    create_access_token, 
    create_refresh_token,
    jwt_required, 
)
from werkzeug.security import generate_password_hash, check_password_hash
from marshmallow import ValidationError
from app import db
from app.models import User
from app.schemas import user_schema, user_signup_schema, user_login_schema
from app.utils import get_current_user_id, check_user_locked
import logging

auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')
logger = logging.getLogger(__name__)


@auth_bp.route('/signup', methods=['POST'])
def signup():
    """Register a new user.
    
    Expected JSON payload:
    {
        "username": "string",
        "email": "string",
        "password": "string"
    }
    
    Returns:
        201: User created successfully with user data
        400: Validation error or user already exists
        500: Server error
    """
    try:
        # Get JSON data from request
        data = request.get_json()
        
        if not data:
            return jsonify({
                'success': False,
                'error': 'No data provided'
            }), 400
        
        # Validate input using UserSignupSchema
        try:
            validated_data = user_signup_schema.load(data)
        except ValidationError as err:
            return jsonify({
                'success': False,
                'error': 'Validation failed',
                'messages': err.messages
            }), 400
        
        # Check if user already exists (username)
        existing_user = User.query.filter_by(username=data['username']).first()
        if existing_user:
            return jsonify({
                'success': False,
                'error': 'Username already exists'
            }), 400
        
        # Check if user already exists (email)
        existing_email = User.query.filter_by(email=data['email']).first()
        if existing_email:
            return jsonify({
                'success': False,
                'error': 'Email already registered'
            }), 400
        
        # Create new user
        new_user = User(
            username=data['username'],
            email=data['email'],
            is_admin=False,
            is_locked=False
        )
        
        # Hash password using werkzeug.security
        new_user.password = generate_password_hash(data['password'])
        
        # Save to database
        db.session.add(new_user)
        db.session.commit()
        
        logger.info(f"New user registered: {new_user.username}")
        
        # Return user data (excluding password)
        return jsonify({
            'success': True,
            'message': 'User created successfully',
            'user': user_schema.dump(new_user)
        }), 201
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error during signup: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to create user',
            'message': str(e)
        }), 500


@auth_bp.route('/login', methods=['POST'])
def login():
    """Login user and return JWT access token.

    IMPORTANT: This endpoint is for REGULAR USERS ONLY.
    Admin accounts must use /admin/login instead.

    Expected JSON payload:
    {
        "email": "string",
        "password": "string"
    }

    Returns:
        200: Login successful with access token
        400: Missing credentials
        401: Invalid credentials
        403: Admin account trying to login (forbidden)
        500: Server error
    """
    try:
        # Get JSON data from request
        data = request.get_json()

        if not data:
            return jsonify({
                'success': False,
                'error': 'No data provided'
            }), 400

        # Validate input using UserLoginSchema
        try:
            validated_data = user_login_schema.load(data)
        except ValidationError as err:
            return jsonify({
                'success': False,
                'error': 'Validation failed',
                'messages': err.messages
            }), 400

        username = validated_data.get('username')
        password = validated_data.get('password')

        # Find user by username or email
        user = User.query.filter(
            (User.username == username) | (User.email == username)
        ).first()

        if not user:
            return jsonify({
                'success': False,
                'error': 'Invalid username/email or password'
            }), 401

        # CRITICAL: Block admin accounts from logging into the user system
        if user.is_admin:
            logger.warning(f"Admin account '{user.username}' attempted to login via user endpoint")
            return jsonify({
                'success': False,
                'error': 'Admin login not allowed',
                'message': 'Administrator accounts cannot log in through the user system. Please use the admin login page instead.',
                'redirect': '/admin/login'
            }), 403

        # Check if user account is locked
        if user.is_locked:
            return jsonify({
                'success': False,
                'error': 'Account is locked',
                'message': 'Your account has been locked. Please contact support.'
            }), 403

        # Verify password using check_password_hash()
        if not check_password_hash(user.password, password):
            return jsonify({
                'success': False,
                'error': 'Invalid username/email or password'
            }), 401

        # Create JWT access token using flask-jwt-extended
        # Convert user.id to string to avoid "Subject must be a string" error
        access_token = create_access_token(identity=str(user.id))
        refresh_token = create_refresh_token(identity=str(user.id))

        logger.info(f"User logged in: {user.username}")

        # Return access token with user data
        return jsonify({
            'success': True,
            'message': 'Login successful',
            'access_token': access_token,
            'refresh_token': refresh_token,
            'user': user_schema.dump(user)
        }), 200

    except Exception as e:
        logger.error(f"Error during login: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Login failed',
            'message': str(e)
        }), 500


@auth_bp.route('/me', methods=['GET'])
@jwt_required()
@check_user_locked
def get_current_user():
    """Get current authenticated user information.
    
    Requires JWT authentication via Authorization header:
    Authorization: Bearer <access_token>
    
    Returns:
        200: Current user data
        401: Unauthorized (invalid or missing token)
        404: User not found
        500: Server error
    """
    try:
        # Get current user ID from JWT claims
        current_user_id = get_current_user_id()
        
        # Find user in database
        user = User.query.get(current_user_id)
        
        if not user:
            return jsonify({
                'success': False,
                'error': 'User not found'
            }), 404
        
        # Return current user data
        return jsonify({
            'success': True,
            'user': user_schema.dump(user)
        }), 200
        
    except Exception as e:
        logger.error(f"Error getting current user: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to get user information',
            'message': str(e)
        }), 500


@auth_bp.route('/logout', methods=['POST'])
@jwt_required()
def logout():
    """Logout current user.
    
    Requires JWT authentication via Authorization header.
    
    Note: JWT tokens are stateless. For production, implement token blacklisting
    or use short-lived tokens with refresh tokens.
    
    Returns:
        200: Logout successful
        401: Unauthorized
        500: Server error
    """
    try:
        # Get current user ID from JWT
        current_user_id = get_current_user_id()
        
        logger.info(f"User logged out: ID {current_user_id}")
        
        return jsonify({
            'success': True,
            'message': 'Logout successful'
        }), 200
        
    except Exception as e:
        logger.error(f"Error during logout: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Logout failed',
            'message': str(e)
        }), 500


@auth_bp.route('/refresh', methods=['POST'])
@jwt_required(refresh=True)
def refresh():
    """Refresh access token using refresh token.
    
    Requires refresh token via Authorization header.
    
    Returns:
        200: New access token
        401: Unauthorized (invalid refresh token)
        500: Server error
    """
    try:
        # Get current user ID from refresh token
        current_user_id = get_current_user_id()
        
        # Create new access token (ensure it's a string)
        new_access_token = create_access_token(identity=str(current_user_id))
        
        return jsonify({
            'success': True,
            'access_token': new_access_token
        }), 200
        
    except Exception as e:
        logger.error(f"Error refreshing token: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to refresh token',
            'message': str(e)
        }), 500


@auth_bp.route('/change-password', methods=['POST'])
@jwt_required()
@check_user_locked
def change_password():
    """Change user password.
    
    Expected JSON payload:
    {
        "current_password": "string",
        "new_password": "string"
    }
    
    Returns:
        200: Password changed successfully
        400: Invalid input
        401: Current password incorrect
        500: Server error
    """
    try:
        # Get current user
        current_user_id = get_current_user_id()
        user = User.query.get(current_user_id)
        
        if not user:
            return jsonify({
                'success': False,
                'error': 'User not found'
            }), 404
        
        # Get JSON data
        data = request.get_json()
        
        if not data:
            return jsonify({
                'success': False,
                'error': 'No data provided'
            }), 400
        
        current_password = data.get('current_password')
        new_password = data.get('new_password')
        
        if not current_password or not new_password:
            return jsonify({
                'success': False,
                'error': 'Current password and new password are required'
            }), 400
        
        # Verify current password
        if not check_password_hash(user.password, current_password):
            return jsonify({
                'success': False,
                'error': 'Current password is incorrect'
            }), 401
        
        # Validate new password length
        if len(new_password) < 6:
            return jsonify({
                'success': False,
                'error': 'New password must be at least 6 characters long'
            }), 400
        
        # Update password
        user.password = generate_password_hash(new_password)
        db.session.commit()
        
        logger.info(f"Password changed for user: {user.username}")
        
        return jsonify({
            'success': True,
            'message': 'Password changed successfully'
        }), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error changing password: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to change password',
            'message': str(e)
        }), 500
