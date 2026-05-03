"""Admin routes blueprint for administrative functions."""
from flask import Blueprint, request, jsonify, render_template, flash, redirect, url_for
from flask_jwt_extended import create_access_token, set_access_cookies, unset_jwt_cookies
from werkzeug.security import check_password_hash
from sqlalchemy import or_, desc
from datetime import datetime, timedelta
from app import db
from app.models import User, Prompt, Video
from app.utils import (
    admin_page_required,
    admin_api_required,
    get_current_user,
    get_pagination_params,
    get_sort_params,
    format_pagination_response,
    success_response,
    error_response,
    paginate_query
)
import logging

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')
logger = logging.getLogger(__name__)


def _json_success(status_code=200, **kwargs):
    return jsonify(success_response(**kwargs)), status_code


def _json_error(error, message, status_code=400, **kwargs):
    body, _ = error_response(error, message, status_code=status_code, **kwargs)
    return jsonify(body), status_code

@admin_bp.route('/')
def admin_index():
    """Redirect to admin login page."""
    return redirect(url_for('admin.admin_login'))


@admin_bp.route('/login', methods=['GET', 'POST'])
def admin_login():
    """Admin login page and handler.

    IMPORTANT: This endpoint is for ADMIN ACCOUNTS ONLY.
    Regular users must use /api/auth/login instead.

    GET: Render admin login page
    POST: Process admin login
    """
    if request.method == 'GET':
        return render_template('admin/admin_login.html')

    try:
        data = request.get_json() if request.is_json else request.form
        username = data.get('username', '').strip()
        password = data.get('password', '')

        if not username or not password:
            if request.is_json:
                return _json_error(
                    'Thiếu thông tin',
                    'Vui lòng nhập tên đăng nhập và mật khẩu',
                    400
                )
            flash('Vui lòng nhập tên đăng nhập và mật khẩu.', 'error')
            return redirect(url_for('admin.admin_login'))

        user = User.query.filter(
            (User.username == username) | (User.email == username)
        ).first()

        if not user:
            if request.is_json:
                return _json_error(
                    'Đăng nhập thất bại',
                    'Tên đăng nhập hoặc mật khẩu không chính xác',
                    401
                )
            flash('Tên đăng nhập hoặc mật khẩu không chính xác.', 'error')
            return redirect(url_for('admin.admin_login'))

        if not user.is_admin:
            logger.warning(f"Non-admin user '{user.username}' attempted to login via admin endpoint")
            if request.is_json:
                return _json_error(
                    'Quyền truy cập bị từ chối',
                    'Chỉ tài khoản quản trị viên mới có thể đăng nhập vào hệ thống quản trị',
                    403
                )
            flash('Chỉ tài khoản quản trị viên mới có thể truy cập trang này.', 'error')
            return redirect(url_for('main.index'))

        if user.is_locked:
            if request.is_json:
                return _json_error(
                    'Tài khoản bị khóa',
                    'Tài khoản quản trị này đã bị khóa',
                    403
                )
            flash('Tài khoản quản trị này đã bị khóa.', 'error')
            return redirect(url_for('admin.admin_login'))

        if not check_password_hash(user.password, password):
            if request.is_json:
                return _json_error(
                    'Đăng nhập thất bại',
                    'Tên đăng nhập hoặc mật khẩu không chính xác',
                    401
                )
            flash('Tên đăng nhập hoặc mật khẩu không chính xác.', 'error')
            return redirect(url_for('admin.admin_login'))

        access_token = create_access_token(identity=str(user.id))

        logger.info(f"Admin logged in: {user.username}")

        if request.is_json:
            response = jsonify(success_response(
                message='Đăng nhập thành công',
                access_token=access_token,
                user=user.to_dict(include_admin=True)
            ))
            set_access_cookies(response, access_token)
            return response, 200

        flash('Đăng nhập thành công.', 'success')
        response = redirect(url_for('admin.admin_dashboard'))
        set_access_cookies(response, access_token)
        return response

    except Exception as e:
        logger.error(f"Error during admin login: {str(e)}")
        if request.is_json:
            return _json_error(
                'Đăng nhập thất bại',
                'Đã xảy ra lỗi trong quá trình đăng nhập',
                500
            )
        flash('Đăng nhập thất bại.', 'error')
        return redirect(url_for('admin.admin_login'))


@admin_bp.route('/dashboard')
@admin_page_required
def admin_dashboard():
    """Admin dashboard page with statistics."""
    try:
        stats = _get_dashboard_stats()
        return render_template(
            'admin/admin_dashboard.html',
            user=None,
            stats=stats
        )
    except Exception as e:
        logger.error(f"Error rendering admin dashboard: {str(e)}")
        flash('Lỗi khi tải bảng điều khiển.', 'error')
        return redirect(url_for('admin.admin_login'))


@admin_bp.route('/users')
@admin_page_required
def admin_users():
    """Admin users management page."""
    try:
        return render_template('admin/admin_users.html', user=None)
    except Exception as e:
        logger.error(f"Error rendering admin users page: {str(e)}")
        flash('Lỗi khi tải trang quản lý người dùng.', 'error')
        return redirect(url_for('admin.admin_dashboard'))


@admin_bp.route('/prompts')
@admin_page_required
def admin_prompts():
    """Admin prompts management page."""
    try:
        return render_template('admin/admin_prompts.html', user=None)
    except Exception as e:
        logger.error(f"Error rendering admin prompts page: {str(e)}")
        flash('Lỗi khi tải trang quản lý prompt.', 'error')
        return redirect(url_for('admin.admin_dashboard'))


@admin_bp.route('/videos')
@admin_page_required
def admin_videos():
    """Admin videos management page."""
    try:
        return render_template('admin/admin_videos.html', user=None)
    except Exception as e:
        logger.error(f"Error rendering admin videos page: {str(e)}")
        flash('Lỗi khi tải trang quản lý video.', 'error')
        return redirect(url_for('admin.admin_dashboard'))


@admin_bp.route('/logout', methods=['GET', 'POST'])
def admin_logout():
    """Clear admin session cookie and return to login page."""
    if request.is_json:
        response = jsonify(success_response(message='Đăng xuất thành công'))
        unset_jwt_cookies(response)
        return response, 200

    flash('Đã đăng xuất.', 'success')
    response = redirect(url_for('admin.admin_login'))
    unset_jwt_cookies(response)
    return response


@admin_bp.route('/api/stats', methods=['GET'])
@admin_api_required
def get_dashboard_stats():
    """Get admin dashboard statistics."""
    try:
        stats = _get_dashboard_stats()
        return _json_success(stats=stats)
    except Exception as e:
        logger.error(f"Error fetching dashboard stats: {str(e)}")
        return _json_error(
            'Lỗi lấy thống kê',
            'Không thể tải thống kê hệ thống',
            500
        )


@admin_bp.route('/api/users', methods=['GET'])
@admin_api_required
def get_all_users():
    """Get all users with filtering, search, and sorting.
    
    Query parameters:
        - search: Search by username or email
        - locked: Filter by locked status (true/false)
        - sort: Sort field (username, email, created_at)
        - order: Sort order (asc, desc)
        - page: Page number (default: 1)
        - per_page: Items per page (default: 20)
    """
    try:
        page, per_page = get_pagination_params()
        sort_field, sort_func = get_sort_params(
            default_sort='created_at',
            default_order='desc',
            allowed_fields=['username', 'email', 'created_at', 'id']
        )
        search = request.args.get('search', '').strip()
        locked_filter = request.args.get('locked', '').lower()
        query = User.query
        if search:
            search_pattern = f'%{search}%'
            query = query.filter(
                or_(
                    User.username.ilike(search_pattern),
                    User.email.ilike(search_pattern)
                )
            )
        
        if locked_filter == 'true':
            query = query.filter_by(is_locked=True)
        elif locked_filter == 'false':
            query = query.filter_by(is_locked=False)
        if sort_field == 'username':
            query = query.order_by(sort_func(User.username))
        elif sort_field == 'email':
            query = query.order_by(sort_func(User.email))
        elif sort_field == 'id':
            query = query.order_by(sort_func(User.id))
        else:
            query = query.order_by(sort_func(User.created_at))
        
        pagination = paginate_query(query, page, per_page)
        users_data = []
        for user in pagination.items:
            user_dict = user.to_dict(include_admin=True)
            user_dict['total_prompts'] = user.prompts.count()
            user_dict['total_videos'] = user.videos.count()
            users_data.append(user_dict)
        
        return _json_success(
            users=users_data,
            pagination=format_pagination_response(pagination)
        )
        
    except Exception as e:
        logger.error(f"Error fetching users: {str(e)}")
        return _json_error(
            'Lỗi lấy danh sách',
            'Không thể tải danh sách người dùng',
            500
        )


@admin_bp.route('/api/users/<int:user_id>/lock', methods=['POST'])
@admin_api_required
def lock_user(user_id):
    """Lock a user account."""
    try:
        user = User.query.get(user_id)
        
        if not user:
            return _json_error(
                'Không tìm thấy',
                'Người dùng không tồn tại',
                404
            )
        
        if user.is_admin:
            return _json_error(
                'Không thể thực hiện',
                'Không thể khóa tài khoản quản trị',
                400
            )
        
        user.is_locked = True
        db.session.commit()
        
        logger.info(f"User locked: {user.username} (ID: {user.id})")
        
        return _json_success(
            message='Đã khóa tài khoản thành công',
            user=user.to_dict(include_admin=True)
        )
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error locking user: {str(e)}")
        return _json_error(
            'Lỗi khóa tài khoản',
            'Không thể khóa tài khoản người dùng',
            500
        )


@admin_bp.route('/api/users/<int:user_id>/unlock', methods=['POST'])
@admin_api_required
def unlock_user(user_id):
    """Unlock a user account."""
    try:
        user = User.query.get(user_id)
        
        if not user:
            return _json_error(
                'Không tìm thấy',
                'Người dùng không tồn tại',
                404
            )
        
        user.is_locked = False
        db.session.commit()
        
        logger.info(f"User unlocked: {user.username} (ID: {user.id})")
        
        return _json_success(
            message='Đã mở khóa tài khoản thành công',
            user=user.to_dict(include_admin=True)
        )
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error unlocking user: {str(e)}")
        return _json_error(
            'Lỗi mở khóa tài khoản',
            'Không thể mở khóa tài khoản người dùng',
            500
        )


@admin_bp.route('/api/prompts', methods=['GET'])
@admin_api_required
def get_all_prompts():
    """Get all prompts with filtering and sorting.
    
    Query parameters:
        - user_id: Filter by user ID
        - source_type: Filter by source type (text/video)
        - start_date: Filter by start date (YYYY-MM-DD)
        - end_date: Filter by end date (YYYY-MM-DD)
        - sort: Sort field (created_at, id)
        - order: Sort order (asc, desc)
        - page: Page number (default: 1)
        - per_page: Items per page (default: 20)
    """
    try:
        page, per_page = get_pagination_params()
        sort_field, sort_func = get_sort_params(
            default_sort='created_at',
            default_order='desc',
            allowed_fields=['created_at', 'id', 'user_id']
        )
        user_id = request.args.get('user_id', type=int)
        source_type = request.args.get('source_type', '').strip()
        start_date = request.args.get('start_date', '').strip()
        end_date = request.args.get('end_date', '').strip()
        query = Prompt.query
        if user_id:
            query = query.filter_by(user_id=user_id)
        
        if source_type:
            query = query.filter_by(source_type=source_type)
        
        if start_date:
            try:
                start_dt = datetime.strptime(start_date, '%Y-%m-%d')
                query = query.filter(Prompt.created_at >= start_dt)
            except ValueError:
                pass
        
        if end_date:
            try:
                end_dt = datetime.strptime(end_date, '%Y-%m-%d') + timedelta(days=1)
                query = query.filter(Prompt.created_at < end_dt)
            except ValueError:
                pass
        
        if sort_field == 'id':
            query = query.order_by(sort_func(Prompt.id))
        elif sort_field == 'user_id':
            query = query.order_by(sort_func(Prompt.user_id))
        else:
            query = query.order_by(sort_func(Prompt.created_at))
        pagination = paginate_query(query, page, per_page)
        prompts_data = []
        for prompt in pagination.items:
            prompt_dict = prompt.to_dict()
            prompt_dict['user'] = prompt.user.to_dict() if prompt.user else None
            prompts_data.append(prompt_dict)
        
        return _json_success(
            prompts=prompts_data,
            pagination=format_pagination_response(pagination)
        )
        
    except Exception as e:
        logger.error(f"Error fetching prompts: {str(e)}")
        return _json_error(
            'Lỗi lấy danh sách',
            'Không thể tải danh sách prompt',
            500
        )


@admin_bp.route('/api/videos', methods=['GET'])
@admin_api_required
def get_all_videos():
    """Get all videos with filtering and sorting.

    Query parameters:
        - user_id: Filter by user ID
        - status: Filter by status (pending/processing/completed/failed)
        - start_date: Filter by start date (YYYY-MM-DD)
        - end_date: Filter by end date (YYYY-MM-DD)
        - sort: Sort field (created_at, id, status)
        - order: Sort order (asc, desc)
        - page: Page number (default: 1)
        - per_page: Items per page (default: 20)
    """
    try:
        page, per_page = get_pagination_params()
        sort_field, sort_func = get_sort_params(
            default_sort='created_at',
            default_order='desc',
            allowed_fields=['created_at', 'id', 'status', 'user_id']
        )

        user_id = request.args.get('user_id', type=int)
        status = request.args.get('status', '').strip()
        start_date = request.args.get('start_date', '').strip()
        end_date = request.args.get('end_date', '').strip()

        query = Video.query

        if user_id:
            query = query.filter_by(user_id=user_id)

        if status:
            query = query.filter_by(status=status)

        if start_date:
            try:
                start_dt = datetime.strptime(start_date, '%Y-%m-%d')
                query = query.filter(Video.created_at >= start_dt)
            except ValueError:
                pass

        if end_date:
            try:
                end_dt = datetime.strptime(end_date, '%Y-%m-%d') + timedelta(days=1)
                query = query.filter(Video.created_at < end_dt)
            except ValueError:
                pass

        if sort_field == 'id':
            query = query.order_by(sort_func(Video.id))
        elif sort_field == 'status':
            query = query.order_by(sort_func(Video.status))
        elif sort_field == 'user_id':
            query = query.order_by(sort_func(Video.user_id))
        else:
            query = query.order_by(sort_func(Video.created_at))

        pagination = paginate_query(query, page, per_page)

        videos_data = []
        for video in pagination.items:
            video_dict = video.to_dict()
            video_dict['user'] = video.user.to_dict() if video.user else None
            video_dict['prompt'] = video.prompt.to_dict() if video.prompt else None
            videos_data.append(video_dict)

        return _json_success(
            videos=videos_data,
            pagination=format_pagination_response(pagination)
        )

    except Exception as e:
        logger.error(f"Error fetching videos: {str(e)}")
        return _json_error(
            'Lỗi lấy danh sách',
            'Không thể tải danh sách video',
            500
        )


@admin_bp.route('/api/prompts/<int:prompt_id>', methods=['GET'])
@admin_api_required
def get_prompt_detail(prompt_id):
    """Get detailed information about a specific prompt."""
    try:
        prompt = Prompt.query.get(prompt_id)

        if not prompt:
            return _json_error(
                'Không tìm thấy',
                'Prompt không tồn tại',
                404
            )

        prompt_dict = prompt.to_dict()
        prompt_dict['user'] = prompt.user.to_dict() if prompt.user else None

        prompt_dict['videos_count'] = prompt.videos.count()

        return _json_success(prompt=prompt_dict)

    except Exception as e:
        logger.error(f"Error fetching prompt detail: {str(e)}")
        return _json_error(
            'Lỗi lấy thông tin',
            'Không thể tải thông tin prompt',
            500
        )


@admin_bp.route('/api/users/<int:user_id>', methods=['DELETE'])
@admin_api_required
def delete_user(user_id):
    """Delete a user account and all related data."""
    try:
        current_user = get_current_user()
        if not current_user:
            return _json_error(
                'Không xác thực',
                'Không tìm thấy thông tin người dùng',
                401
            )

        if current_user.id == user_id:
            return _json_error(
                'Không thể thực hiện',
                'Không thể xóa tài khoản của chính mình',
                400
            )

        user = User.query.get(user_id)
        if not user:
            return _json_error(
                'Không tìm thấy',
                'Người dùng không tồn tại',
                404
            )

        if user.is_admin:
            return _json_error(
                'Không thể thực hiện',
                'Không thể xóa tài khoản quản trị khác',
                400
            )

        username = user.username
        user_stats = user.get_stats()

        db.session.delete(user)
        db.session.commit()

        logger.info(f"User deleted by admin: {username} (ID: {user_id}) - "
                   f"Prompts: {user_stats['total_prompts']}, Videos: {user_stats['total_videos']}")

        return _json_success(
            message=f'Đã xóa người dùng "{username}" thành công',
            deleted_user={'id': user_id, 'username': username},
            stats_deleted=user_stats
        )

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting user: {str(e)}")
        return _json_error(
            'Lỗi xóa người dùng',
            'Không thể xóa tài khoản người dùng',
            500
        )


@admin_bp.route('/api/prompts/<int:prompt_id>', methods=['DELETE'])
@admin_api_required
def delete_prompt(prompt_id):
    """Delete a prompt and all related videos."""
    try:
        prompt = Prompt.query.get(prompt_id)

        if not prompt:
            return _json_error(
                'Không tìm thấy',
                'Prompt không tồn tại',
                404
            )

        prompt_info = {
            'id': prompt.id,
            'user_id': prompt.user_id,
            'username': prompt.user.username if prompt.user else 'N/A',
            'source_type': prompt.source_type
        }
        videos_count = prompt.videos.count()

        db.session.delete(prompt)
        db.session.commit()

        logger.info(f"Prompt deleted by admin: ID {prompt_id} "
                   f"(User: {prompt_info['username']}, Videos: {videos_count})")

        return _json_success(
            message=f'Đã xóa prompt ID {prompt_id} thành công',
            deleted_prompt=prompt_info,
            videos_deleted=videos_count
        )

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting prompt: {str(e)}")
        return _json_error(
            'Lỗi xóa prompt',
            'Không thể xóa prompt',
            500
        )


@admin_bp.route('/api/videos/<int:video_id>', methods=['DELETE'])
@admin_api_required
def delete_video(video_id):
    """Delete a video record."""
    try:
        video = Video.query.get(video_id)

        if not video:
            return _json_error(
                'Không tìm thấy',
                'Video không tồn tại',
                404
            )

        video_info = {
            'id': video.id,
            'user_id': video.user_id,
            'username': video.user.username if video.user else 'N/A',
            'status': video.status,
            'provider': video.provider
        }

        db.session.delete(video)
        db.session.commit()

        logger.info(f"Video deleted by admin: ID {video_id} "
                   f"(User: {video_info['username']}, Status: {video_info['status']})")

        return _json_success(
            message=f'Đã xóa video ID {video_id} thành công',
            deleted_video=video_info
        )

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting video: {str(e)}")
        return _json_error(
            'Lỗi xóa video',
            'Không thể xóa video',
            500
        )

def _get_dashboard_stats():
    """Get dashboard statistics."""
    total_users = User.query.filter_by(is_admin=False).count()
    locked_users = User.query.filter_by(is_admin=False, is_locked=True).count()
    active_users = total_users - locked_users

    total_prompts = Prompt.query.count()
    text_prompts = Prompt.query.filter_by(source_type='text').count()
    video_prompts = Prompt.query.filter_by(source_type='video').count()

    total_videos = Video.query.count()
    pending_videos = Video.query.filter_by(status='pending').count()
    processing_videos = Video.query.filter_by(status='processing').count()
    completed_videos = Video.query.filter_by(status='completed').count()
    failed_videos = Video.query.filter_by(status='failed').count()

    recent_users = User.query.filter_by(is_admin=False)\
        .order_by(desc(User.created_at))\
        .limit(5).all()
    
    recent_prompts = Prompt.query\
        .order_by(desc(Prompt.created_at))\
        .limit(5).all()
    
    recent_videos = Video.query\
        .order_by(desc(Video.created_at))\
        .limit(5).all()
    
    return {
        'users': {
            'total': total_users,
            'active': active_users,
            'locked': locked_users,
            'recent': [u.to_dict(include_admin=True) for u in recent_users]
        },
        'prompts': {
            'total': total_prompts,
            'text': text_prompts,
            'video': video_prompts,
            'recent': [p.to_dict() for p in recent_prompts]
        },
        'videos': {
            'total': total_videos,
            'pending': pending_videos,
            'processing': processing_videos,
            'completed': completed_videos,
            'failed': failed_videos,
            'recent': [v.to_dict() for v in recent_videos]
        }
    }
