"""API routes blueprint for prompt and video management."""
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required
from marshmallow import ValidationError
from sqlalchemy import desc
from app import db
from app.models import User, Prompt
from app.schemas import prompt_schema, prompts_schema
from app.services.gemini_service import GeminiService
from app.utils import get_current_user_id, has_prompt_source_type_column, user_required
import logging

api_bp = Blueprint('api', __name__, url_prefix='/api')
logger = logging.getLogger(__name__)


@api_bp.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint."""
    return jsonify({
        'success': True,
        'status': 'healthy',
        'message': 'API is running'
    }), 200


@api_bp.route('/stats', methods=['GET'])
@user_required
def get_user_stats():
    """Get current user's statistics.

    Returns:
        200: User statistics
        401: Unauthorized
        403: Admin access denied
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
        
        # Get statistics
        stats = user.get_stats()
        
        return jsonify({
            'success': True,
            'stats': stats
        }), 200
        
    except Exception as e:
        logger.error(f"Error getting user stats: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to get stats',
            'message': str(e)
        }), 500


@api_bp.route('/gemini/keys/stats', methods=['GET'])
def get_api_key_stats():
    """Get API key rotation statistics."""
    try:
        from app.services.api_key_manager import get_api_key_manager
        
        key_manager = get_api_key_manager()
        stats = key_manager.get_stats()
        
        return jsonify({
            'success': True,
            'stats': stats
        }), 200
        
    except Exception as e:
        logger.error(f"Error getting API key stats: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to get stats',
            'message': str(e)
        }), 500


@api_bp.route('/gemini/models', methods=['GET'])
def list_gemini_models():
    """List available Gemini models."""
    try:
        import google.generativeai as genai
        import os
        
        api_key = os.environ.get('GEMINI_API_KEY')
        if not api_key:
            return jsonify({
                'success': False,
                'error': 'GEMINI_API_KEY not configured'
            }), 500
        
        genai.configure(api_key=api_key)
        
        # List all available models
        models = genai.list_models()
        
        model_list = []
        for model in models:
            model_list.append({
                'name': model.name,
                'display_name': model.display_name,
                'description': model.description,
                'supported_methods': model.supported_generation_methods
            })
        
        return jsonify({
            'success': True,
            'models': model_list,
            'count': len(model_list)
        }), 200
        
    except Exception as e:
        logger.error(f"Error listing Gemini models: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to list models',
            'message': str(e)
        }), 500


@api_bp.route('/prompts/optimize', methods=['POST'])
@jwt_required()
@user_required
def optimize_prompt():
    """Optimize a prompt using Gemini AI service.

    Expected JSON payload:
    {
        "prompt": "original prompt text"
    }

    Returns:
        200: Optimized prompt with suggestions
        400: Validation error
        401: Unauthorized
        403: Admin access denied
        500: Server error
    """
    try:
        # Get current user
        current_user_id = get_current_user_id()
        logger.info(f"Optimize prompt request from user ID: {current_user_id}")
        
        # Get JSON data
        data = request.get_json()
        logger.info(f"Request data: {data}")
        
        if not data:
            logger.warning("No data provided in request")
            return jsonify({
                'success': False,
                'error': 'No data provided'
            }), 400
        
        # Validate input
        original_prompt = data.get('prompt')
        if not original_prompt or not original_prompt.strip():
            logger.warning("Empty prompt provided")
            return jsonify({
                'success': False,
                'error': 'Prompt is required'
            }), 400
        
        # Get language and advanced options
        language = data.get('language')
        if language not in {'en', 'vi'}:
            language = None
        style = data.get('style', '')
        mood = data.get('mood', '')
        camera_movement = data.get('cameraMovement', '')
        lighting = data.get('lighting', '')
        aspect_ratio = data.get('aspectRatio', '')
        duration = data.get('duration', '')
        
        # Call Gemini service to optimize prompt with all advanced options
        gemini_service = GeminiService()
        optimization_result = gemini_service.optimize_prompt(
            original_prompt,
            language=language,
            style=style,
            mood=mood,
            camera_movement=camera_movement,
            lighting=lighting,
            aspect_ratio=aspect_ratio,
            duration=duration,
        )
        
        optimized_text = optimization_result.get('optimized', original_prompt)
        structured_prompt = optimization_result.get('structured_prompt', {})
        suggestions = optimization_result.get('suggestions', [])
        negative_prompt = optimization_result.get('negative_prompt', '')

        # Save to database — source_type is used when column exists.
        prompt_data = {
            'user_id': current_user_id,
            'original_prompt': original_prompt,
            'optimized_prompt': optimized_text,
            'structured_prompt': structured_prompt,
            'negative_prompt': negative_prompt,
            'suggestions': suggestions,
        }
        if has_prompt_source_type_column():
            prompt_data['source_type'] = 'text'
        prompt_obj = Prompt(**prompt_data)
        db.session.add(prompt_obj)
        db.session.commit()

        logger.info(f"Prompt optimized and saved: ID {prompt_obj.id}")

        # Return optimized prompt with structured data
        return jsonify({
            'success': True,
            'message': 'Prompt optimized successfully',
            'prompt_id': prompt_obj.id,
            'original_prompt': original_prompt,
            'optimized': optimized_text,           # primary key per spec
            'optimized_prompt': optimized_text,    # backward compatibility
            'structured_prompt': structured_prompt,
            'suggestions': suggestions,
            'negative_prompt': negative_prompt
        }), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error optimizing prompt: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to optimize prompt',
            'message': str(e)
        }), 500


@api_bp.route('/prompts', methods=['GET'])
@jwt_required()
@user_required
def get_prompts():
    """Get all prompts for the current user with pagination.

    Query parameters:
        - page: Page number (default: 1)
        - per_page: Items per page (default: 10, max: 100)

    Returns:
        200: List of prompts
        401: Unauthorized
        403: Admin access denied
        500: Server error
    """
    try:
        # Get current user
        current_user_id = get_current_user_id()
        
        # Get pagination parameters
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 10, type=int)

        # Limit per_page to prevent abuse
        per_page = min(per_page, 100)

        has_source_type = has_prompt_source_type_column()

        # Optional source_type filter — dashboard uses source_type=text to keep
        # text-prompt history separated from video-generation prompt stubs.
        source_type_filter = request.args.get('source_type')

        # Query prompts for current user with pagination
        query = Prompt.query.filter_by(user_id=current_user_id)
        if source_type_filter == 'text':
            if has_source_type:
                query = query.filter(Prompt.source_type == 'text')
            else:
                query = query.filter(~Prompt.videos.any())
        elif source_type_filter and has_source_type:
            query = query.filter(Prompt.source_type == source_type_filter)

        pagination = query.order_by(desc(Prompt.created_at))\
            .paginate(page=page, per_page=per_page, error_out=False)
        
        prompts = pagination.items
        
        # Serialize using PromptSchema
        prompts_data = prompts_schema.dump(prompts)
        
        return jsonify({
            'success': True,
            'prompts': prompts_data,
            'pagination': {
                'page': pagination.page,
                'per_page': pagination.per_page,
                'total': pagination.total,
                'pages': pagination.pages,
                'has_next': pagination.has_next,
                'has_prev': pagination.has_prev
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Error fetching prompts: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to fetch prompts',
            'message': str(e)
        }), 500


@api_bp.route('/prompts', methods=['POST'])
@jwt_required()
@user_required
def create_prompt():
    """Create a new prompt for the current user.

    Expected JSON payload:
    {
        "original_prompt": "prompt text",
        "optimized_prompt": "optimized text (optional)",
        "suggestions": ["suggestion1", "suggestion2"] (optional)
    }

    Returns:
        201: Created prompt
        400: Validation error
        401: Unauthorized
        403: Admin access denied
        500: Server error
    """
    try:
        # Get current user
        current_user_id = get_current_user_id()
        
        # Get JSON data
        data = request.get_json()
        
        if not data:
            return jsonify({
                'success': False,
                'error': 'No data provided'
            }), 400
        
        # Validate input using PromptSchema
        try:
            prompt_schema.load(data, partial=True)
        except ValidationError as err:
            return jsonify({
                'success': False,
                'error': 'Validation failed',
                'messages': err.messages
            }), 400
        
        # Create new prompt — source_type is used when column exists.
        prompt_data = {
            'user_id': current_user_id,
            'original_prompt': data.get('original_prompt'),
            'optimized_prompt': data.get('optimized_prompt'),
            'suggestions': data.get('suggestions', []),
        }
        if has_prompt_source_type_column():
            prompt_data['source_type'] = 'text'
        new_prompt = Prompt(**prompt_data)
        
        db.session.add(new_prompt)
        db.session.commit()
        
        logger.info(f"Prompt created: ID {new_prompt.id}")
        
        # Return created prompt
        return jsonify({
            'success': True,
            'message': 'Prompt created successfully',
            'prompt': prompt_schema.dump(new_prompt)
        }), 201
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error creating prompt: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to create prompt',
            'message': str(e)
        }), 500


@api_bp.route('/prompts/<int:id>', methods=['GET'])
@jwt_required()
@user_required
def get_prompt(id):
    """Get a single prompt by ID.

    Args:
        id: Prompt ID

    Returns:
        200: Prompt data
        401: Unauthorized
        403: Forbidden (not owner or admin access denied)
        404: Prompt not found
        500: Server error
    """
    try:
        # Get current user
        current_user_id = get_current_user_id()
        
        # Find prompt by ID
        prompt = Prompt.query.get(id)
        
        if not prompt:
            return jsonify({
                'success': False,
                'error': 'Prompt not found'
            }), 404
        
        # Verify ownership
        if prompt.user_id != current_user_id:
            return jsonify({
                'success': False,
                'error': 'You do not have permission to access this prompt'
            }), 403
        
        # Return prompt data
        return jsonify({
            'success': True,
            'prompt': prompt_schema.dump(prompt)
        }), 200
        
    except Exception as e:
        logger.error(f"Error fetching prompt: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to fetch prompt',
            'message': str(e)
        }), 500


@api_bp.route('/prompts/<int:id>', methods=['PUT'])
@jwt_required()
@user_required
def update_prompt(id):
    """Update a prompt by ID.

    Args:
        id: Prompt ID

    Expected JSON payload:
    {
        "original_prompt": "updated text (optional)",
        "optimized_prompt": "updated text (optional)",
        "suggestions": ["suggestion1"] (optional)
    }

    Returns:
        200: Updated prompt
        400: Validation error
        401: Unauthorized
        403: Forbidden (not owner or admin access denied)
        404: Prompt not found
        500: Server error
    """
    try:
        # Get current user
        current_user_id = get_current_user_id()
        
        # Find prompt by ID
        prompt = Prompt.query.get(id)
        
        if not prompt:
            return jsonify({
                'success': False,
                'error': 'Prompt not found'
            }), 404
        
        # Verify ownership
        if prompt.user_id != current_user_id:
            return jsonify({
                'success': False,
                'error': 'You do not have permission to update this prompt'
            }), 403
        
        # Get JSON data
        data = request.get_json()
        
        if not data:
            return jsonify({
                'success': False,
                'error': 'No data provided'
            }), 400
        
        # Update fields
        if 'original_prompt' in data:
            prompt.original_prompt = data['original_prompt']
        if 'optimized_prompt' in data:
            prompt.optimized_prompt = data['optimized_prompt']
        if 'structured_prompt' in data:
            prompt.structured_prompt = data['structured_prompt']
        if 'negative_prompt' in data:
            prompt.negative_prompt = data['negative_prompt']
        if 'suggestions' in data:
            prompt.suggestions = data['suggestions']
        
        db.session.commit()
        
        logger.info(f"Prompt updated: ID {prompt.id}")
        
        # Return updated prompt
        return jsonify({
            'success': True,
            'message': 'Prompt updated successfully',
            'prompt': prompt_schema.dump(prompt)
        }), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error updating prompt: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to update prompt',
            'message': str(e)
        }), 500


@api_bp.route('/prompts/<int:id>', methods=['DELETE'])
@jwt_required()
@user_required
def delete_prompt(id):
    """Delete a prompt by ID.

    Args:
        id: Prompt ID

    Returns:
        204: Deleted successfully (no content)
        401: Unauthorized
        403: Forbidden (not owner or admin access denied)
        404: Prompt not found
        500: Server error
    """
    try:
        # Get current user
        current_user_id = get_current_user_id()
        
        # Find prompt by ID
        prompt = Prompt.query.get(id)
        
        if not prompt:
            return jsonify({
                'success': False,
                'error': 'Prompt not found'
            }), 404
        
        # Verify ownership
        if prompt.user_id != current_user_id:
            return jsonify({
                'success': False,
                'error': 'You do not have permission to delete this prompt'
            }), 403
        
        # Delete prompt
        db.session.delete(prompt)
        db.session.commit()
        
        logger.info(f"Prompt deleted: ID {id}")
        
        # Return 204 no content
        return '', 204
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting prompt: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to delete prompt',
            'message': str(e)
        }), 500


@api_bp.route('/prompts/suggestions/<prompt_type>', methods=['GET'])
@jwt_required()
@user_required
def get_prompt_suggestions(prompt_type):
    """Get prompt suggestions for different video types.

    Args:
        prompt_type: Type of prompt (cinematic, tutorial, product_demo, general)

    Returns:
        200: Suggestions and tips
        401: Unauthorized
        403: Admin access denied
        500: Server error
    """
    try:
        gemini_service = GeminiService()
        suggestions = gemini_service.get_prompt_suggestions(prompt_type)
        
        return jsonify({
            'success': True,
            'prompt_type': prompt_type,
            'suggestions': suggestions
        }), 200
        
    except Exception as e:
        logger.error(f"Error fetching suggestions: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to fetch suggestions',
            'message': str(e)
        }), 500
