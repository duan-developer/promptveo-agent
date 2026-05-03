"""Main routes blueprint for frontend views."""
from flask import Blueprint, render_template, jsonify, request, flash, redirect, url_for
from app.models import User, Prompt, Video
from app.utils import has_prompt_source_type_column, get_current_user_id, user_required
import logging

main_bp = Blueprint('main', __name__)
logger = logging.getLogger(__name__)


@main_bp.route('/')
def index():
    """Home page route.
    
    Returns:
        Rendered index.html template with initial data
    """
    try:
        # Get some statistics for the homepage
        total_videos = Video.query.filter_by(status='completed').count()
        total_users = User.query.count()
        
        # Featured templates/categories
        featured_categories = [
            {
                'name': 'Cinematic',
                'description': 'Create stunning cinematic videos with professional camera work',
                'icon': '🎬'
            },
            {
                'name': 'Tutorial',
                'description': 'Educational content with clear demonstrations',
                'icon': '📚'
            },
            {
                'name': 'Product Demo',
                'description': 'Showcase products with professional presentation',
                'icon': '🛍️'
            }
        ]
        
        return render_template(
            'index.html',
            total_videos=total_videos,
            total_users=total_users,
            featured_categories=featured_categories
        )
    except Exception as e:
        logger.error(f"Error rendering index: {str(e)}")
        return render_template('index.html')


@main_bp.route('/auth')
def auth():
    """Authentication page (login/signup).
    
    Returns:
        Rendered auth.html template
    """
    return render_template('auth.html')


@main_bp.route('/dashboard')
@user_required
def dashboard():
    """Dashboard page route.

    REQUIRES USER AUTHENTICATION. Admins must use the admin panel instead.

    Returns:
        Rendered dashboard.html template with user data
    """
    try:
        # Get current user (guaranteed by @user_required decorator)
        current_user_id = get_current_user_id()
        user = User.query.get(current_user_id)

        if not user:
            flash('User account error.', 'error')
            return redirect(url_for('main.auth'))

        # Build user data
        user_data = {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'created_at': user.created_at,
        }

        # Get user statistics
        prompts_count = Prompt.query.filter_by(user_id=current_user_id).count()
        videos_count = Video.query.filter_by(user_id=current_user_id).count()
        completed_videos = Video.query.filter_by(
            user_id=current_user_id,
            status='completed'
        ).count()
        processing_videos = Video.query.filter_by(
            user_id=current_user_id,
            status='processing'
        ).count()

        user_stats = {
            'prompts': prompts_count,
            'videos': videos_count,
            'completed_videos': completed_videos,
            'processing_videos': processing_videos,
        }

        # Recent activity previews - get text prompts only
        has_source_type = has_prompt_source_type_column()
        recent_prompts = (
            Prompt.query
            .filter_by(user_id=current_user_id)
            .filter(
                Prompt.source_type == 'text'
                if has_source_type else ~Prompt.videos.any()
            )
            .order_by(Prompt.created_at.desc())
            .limit(5).all()
        )
        recent_videos = (
            Video.query
            .filter_by(user_id=current_user_id)
            .order_by(Video.created_at.desc())
            .limit(5).all()
        )
        user_data['recent_prompts'] = [p.to_dict() for p in recent_prompts]
        user_data['recent_videos'] = [v.to_dict() for v in recent_videos]

        return render_template(
            'dashboard.html',
            user=user_data,
            stats=user_stats
        )

    except Exception as e:
        logger.error(f"Error rendering dashboard: {str(e)}")
        return render_template('dashboard.html')


@main_bp.route('/editor')
def editor():
    """Prompt editor page route.

    Returns:
        Rendered editor.html template with prompt templates
    """
    try:
        # Get prompt templates for the editor
        templates = _get_prompt_templates()
        
        return render_template(
            'editor.html',
            templates=templates
        )
        
    except Exception as e:
        logger.error(f"Error rendering editor: {str(e)}")
        return render_template('editor.html', templates=[])


@main_bp.route('/templates')
def get_templates():
    """Get list of all available prompt templates.
    
    Returns:
        JSON list of prompt templates
    """
    try:
        templates = _get_prompt_templates()
        
        return jsonify({
            'success': True,
            'templates': templates
        }), 200
        
    except Exception as e:
        logger.error(f"Error fetching templates: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to fetch templates',
            'message': str(e)
        }), 500


@main_bp.route('/settings')
@user_required
def settings():
    """Settings page route.

    REQUIRES USER AUTHENTICATION. Admins cannot access this page.

    Returns:
        Rendered settings.html template with user data
    """
    try:
        # Get current user (guaranteed by @user_required decorator)
        current_user_id = get_current_user_id()
        user = User.query.get(current_user_id)

        if not user:
            flash('User account error.', 'error')
            return redirect(url_for('main.auth'))

        user_data = {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'created_at': user.created_at.isoformat() if user.created_at else None
        }

        return render_template(
            'settings.html',
            user=user_data
        )

    except Exception as e:
        logger.error(f"Error rendering settings: {str(e)}")
        return render_template('settings.html')


@main_bp.route('/about')
def about():
    """About page — Giới thiệu PromptVeo."""
    return render_template('about.html')


@main_bp.route('/contact', methods=['GET', 'POST'])
def contact():
    """Contact page — Liên hệ.

    GET:  Render the contact form.
    POST: Log the submission and flash a success message.
          Real email delivery can be wired in later.
    """
    if request.method == 'POST':
        name    = request.form.get('name', '').strip()
        email   = request.form.get('email', '').strip()
        subject = request.form.get('subject', '').strip()
        message = request.form.get('message', '').strip()

        # Server-side logging — replace with actual mailer when ready
        logger.info(
            "Contact form submission | name=%s | email=%s | subject=%s",
            name, email, subject
        )

        flash('Cảm ơn bạn đã liên hệ! Chúng tôi sẽ phản hồi sớm nhất có thể.', 'success')
        return redirect(url_for('main.contact'))

    return render_template('contact.html')


@main_bp.route('/video-generator')
def video_generator():
    """AI Video Generator page — Tạo Video AI.

    Returns:
        Rendered video_generator.html template
    """
    return render_template('video_generator.html')


def _get_prompt_templates():
    """Get list of prompt templates.
    
    Returns:
        List of template dictionaries
    """
    templates = [
        {
            'id': 'cinematic_landscape',
            'name': 'Cinematic Landscape',
            'category': 'cinematic',
            'description': 'Wide sweeping shots of beautiful landscapes with cinematic camera movement',
            'example_prompt': 'Aerial drone shot, golden hour lighting, sweeping over misty mountain peaks, '
                            'cinematic color grading, slow forward movement, 4K quality, depth of field',
            'tags': ['landscape', 'aerial', 'cinematic']
        },
        {
            'id': 'portrait_closeup',
            'name': 'Portrait Close-up',
            'category': 'cinematic',
            'description': 'Intimate portrait shots with professional lighting and shallow depth of field',
            'example_prompt': 'Close-up portrait, soft diffused lighting, shallow depth of field with bokeh, '
                            'subject looking into camera, slight camera push in, warm tones, cinematic quality',
            'tags': ['portrait', 'closeup', 'cinematic']
        },
        {
            'id': 'product_showcase',
            'name': 'Product Showcase',
            'category': 'product_demo',
            'description': 'Professional product presentation with smooth rotation and studio lighting',
            'example_prompt': '360-degree turntable rotation of product on white seamless background, '
                            'three-point studio lighting, clean and minimal, commercial quality, 4K',
            'tags': ['product', 'commercial', 'professional']
        },
        {
            'id': 'tutorial_demo',
            'name': 'Tutorial Demo',
            'category': 'tutorial',
            'description': 'Clear demonstration shots perfect for instructional content',
            'example_prompt': 'Top-down view of hands working on desk, bright even lighting, '
                            'clear visibility of process, stable camera, clean background',
            'tags': ['tutorial', 'educational', 'demonstration']
        },
        {
            'id': 'time_lapse',
            'name': 'Time Lapse',
            'category': 'cinematic',
            'description': 'Time-lapse sequences showing change over time',
            'example_prompt': 'Time-lapse of city skyline at sunset transitioning to night, '
                            'lights turning on, clouds moving, stable locked camera position',
            'tags': ['timelapse', 'transition', 'atmospheric']
        },
        {
            'id': 'action_sequence',
            'name': 'Action Sequence',
            'category': 'cinematic',
            'description': 'Dynamic action shots with fast camera movement',
            'example_prompt': 'Fast-paced action sequence, dynamic camera following subject, '
                            'motion blur for speed effect, dramatic lighting, high energy',
            'tags': ['action', 'dynamic', 'fast-paced']
        },
        {
            'id': 'product_lifestyle',
            'name': 'Product Lifestyle',
            'category': 'product_demo',
            'description': 'Products shown in real-world usage scenarios',
            'example_prompt': 'Product in natural lifestyle setting, person using product, '
                            'authentic casual vibe, natural lighting, relatable context',
            'tags': ['lifestyle', 'authentic', 'product']
        },
        {
            'id': 'nature_macro',
            'name': 'Nature Macro',
            'category': 'cinematic',
            'description': 'Extreme close-ups of natural subjects with beautiful details',
            'example_prompt': 'Macro shot of water droplets on flower petals, morning dew, '
                            'shallow depth of field, soft natural lighting, peaceful atmosphere',
            'tags': ['macro', 'nature', 'detailed']
        }
    ]
    
    return templates

