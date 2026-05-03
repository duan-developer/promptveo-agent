"""Utility functions for the application."""
from functools import wraps, lru_cache
from flask import jsonify, redirect, url_for, request, flash
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request
from sqlalchemy import inspect, desc, asc
from app import db


def get_current_user_id():
    """Return the current user ID from JWT."""
    user_id = get_jwt_identity()
    if user_id:
        try:
            return int(user_id)
        except (ValueError, TypeError):
            if isinstance(user_id, str):
                from app.models import User
                user = User.query.filter(
                    (User.username == user_id) | (User.email == user_id)
                ).first()
                if user:
                    return user.id
            return None
    return None


def get_current_user():
    """Return the current user object from JWT."""
    from app.models import User
    user_id = get_current_user_id()
    if user_id:
        return User.query.get(user_id)
    return None


def user_required(f):
    """Require regular-user access for API routes."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if request.is_json or request.path.startswith('/api'):
            try:
                verify_jwt_in_request()
            except Exception:
                return jsonify({
                    'success': False,
                    'error': 'Authentication required',
                    'message': 'Please log in as a user to continue'
                }), 401

            user = get_current_user()
            if not user:
                return jsonify({
                    'success': False,
                    'error': 'User not found',
                    'message': 'User account does not exist'
                }), 404

            if user.is_locked:
                return jsonify({
                    'success': False,
                    'error': 'Account locked',
                    'message': 'Your account has been locked. Please contact support.'
                }), 403

            if user.is_admin:
                return jsonify({
                    'success': False,
                    'error': 'Admin access denied',
                    'message': 'Admin accounts cannot access user features. Please use the admin panel to manage data.'
                }), 403

        return f(*args, **kwargs)

    return decorated_function


def _enforce_admin_access(api_mode=False):
    """Shared admin authorization guard."""
    try:
        verify_jwt_in_request(locations=['headers', 'cookies'])
    except Exception:
        if api_mode:
            return jsonify({
                'success': False,
                'error': 'Authentication required',
                'message': 'Please log in as an administrator to continue'
            }), 401
        flash('Please log in first.', 'error')
        return redirect(url_for('admin.admin_login'))

    user = get_current_user()
    if not user:
        if api_mode:
            return jsonify({
                'success': False,
                'error': 'Authentication required',
                'message': 'Admin account does not exist'
            }), 401
        flash('Please log in first.', 'error')
        return redirect(url_for('admin.admin_login'))

    if user.is_locked:
        if api_mode:
            return jsonify({
                'success': False,
                'error': 'Account locked',
                'message': 'Your admin account has been locked. Please contact support.'
            }), 403
        flash('Your admin account has been locked.', 'error')
        return redirect(url_for('main.index'))

    if not user.is_admin:
        if api_mode:
            return jsonify({
                'success': False,
                'error': 'Admin access required',
                'message': 'You do not have permission to access the admin area.'
            }), 403
        flash('You do not have permission to access the admin area.', 'error')
        return redirect(url_for('main.index'))

    return None


def admin_page_required(f):
    """Require admin authentication for server-rendered admin pages."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        auth_error = _enforce_admin_access(api_mode=False)
        if auth_error:
            return auth_error
        return f(*args, **kwargs)

    return decorated_function


def admin_api_required(f):
    """Require admin authentication for JSON/API admin endpoints."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        auth_error = _enforce_admin_access(api_mode=True)
        if auth_error:
            return auth_error
        return f(*args, **kwargs)

    return decorated_function


def check_user_locked(f):
    """Reject locked users."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        if user and user.is_locked:
            if request.is_json:
                return jsonify({
                    'success': False,
                    'error': 'Account locked',
                    'message': 'Your account has been locked. Please contact support.'
                }), 403
            flash('Your account has been locked.', 'error')
            return redirect(url_for('main.index'))

        return f(*args, **kwargs)

    return decorated_function


@lru_cache(maxsize=1)
def has_prompt_source_type_column():
    """Check whether prompts.source_type exists in the current database."""
    inspector = inspect(db.engine)
    columns = {col['name'] for col in inspector.get_columns('prompts')}
    return 'source_type' in columns


def paginate_query(query, page=1, per_page=20, max_per_page=100):
    """Apply pagination to a SQLAlchemy query."""
    page = max(1, int(page))
    per_page = min(max(1, int(per_page)), max_per_page)

    return query.paginate(
        page=page,
        per_page=per_page,
        error_out=False
    )


def get_pagination_params():
    """Extract pagination parameters from request args."""
    try:
        page = int(request.args.get('page', 1))
        page = max(1, page)
    except (ValueError, TypeError):
        page = 1

    try:
        per_page = int(request.args.get('per_page', 20))
        per_page = max(1, min(per_page, 100))
    except (ValueError, TypeError):
        per_page = 20

    return page, per_page


def get_sort_params(default_sort='created_at', default_order='desc', allowed_fields=None):
    """Extract sort parameters from request args."""
    sort_field = request.args.get('sort', default_sort)
    sort_order = request.args.get('order', default_order).lower()

    if allowed_fields and sort_field not in allowed_fields:
        sort_field = default_sort

    sort_func = desc if sort_order == 'desc' else asc

    return sort_field, sort_func


def format_pagination_response(pagination):
    """Format pagination metadata."""
    return {
        'page': pagination.page,
        'per_page': pagination.per_page,
        'total': pagination.total,
        'pages': pagination.pages,
        'has_next': pagination.has_next,
        'has_prev': pagination.has_prev,
        'next_page': pagination.page + 1 if pagination.has_next else None,
        'prev_page': pagination.page - 1 if pagination.has_prev else None
    }


def success_response(data=None, message=None, **kwargs):
    """Create a standardized success JSON response."""
    response = {'success': True}

    if message:
        response['message'] = message

    if data is not None:
        response['data'] = data

    response.update(kwargs)

    return response


def error_response(error, message=None, status_code=400, **kwargs):
    """Create a standardized error JSON response."""
    response = {
        'success': False,
        'error': error
    }

    if message:
        response['message'] = message

    response.update(kwargs)

    return response, status_code
