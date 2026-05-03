"""Video generation routes backed by Leonardo AI."""
import logging

from flask import Blueprint, jsonify, request
from sqlalchemy import desc

from app import db
from app.models import Prompt, Video
from app.schemas import video_schema, videos_schema
from app.services.leonardo_video_service import LeonardoVideoService
from app.utils import has_prompt_source_type_column, get_current_user_id, user_required

logger = logging.getLogger(__name__)

videos_bp = Blueprint('videos', __name__, url_prefix='/api/videos')

_FORCED_DURATION = '6s'
_VALID_ASPECT_RATIOS = {'16:9', '9:16', '1:1', '4:3'}

@videos_bp.route('/generate', methods=['POST'])
@user_required
def generate_video():
    """Submit a new video generation job to Leonardo AI.

    Expected JSON payload::

        {
            "prompt":          "…",    (required)
            "prompt_id":       123,    (optional — link to an existing Prompt record)
            "aspect_ratio":    "16:9", (optional, default 16:9)
            "generate_audio":  false,  (optional — backend decides final state)
        }

    Fields ignored if sent: ``duration``, ``resolution``, ``model``.
    Duration is always forced to '6s'; model is chosen by the backend.

    Returns HTTP 200 immediately with::

        {
            "success":      true,
            "video_id":     int,
            "status":       "processing",
            "audio_notice": str | null   // set when audio was requested but downgraded
        }

    Frontend should then poll ``/generate/<video_id>/status``.
    """
    try:
        current_user_id = get_current_user_id()
        if not current_user_id:
            return jsonify({'success': False, 'error': 'Unauthorized'}), 401

        logger.info(f"Video generation request from user {current_user_id}")

        try:
            data = request.get_json()
            logger.info(f"Request data received: {type(data)} - {data}")
        except Exception as json_err:
            logger.error(f"Failed to parse JSON request: {json_err}")
            return jsonify({'success': False, 'error': 'Invalid JSON in request'}), 400

        if not data:
            logger.warning("No data provided in request")
            return jsonify({'success': False, 'error': 'No data provided'}), 400

        if not isinstance(data, dict):
            logger.error(f"Request data is not a dict: {type(data)} - {data}")
            return jsonify({'success': False, 'error': 'Request data must be a JSON object'}), 400

        prompt_text = data.get('prompt', '').strip()
        if not prompt_text:
            return jsonify({'success': False, 'error': 'Prompt is required'}), 400

        requested_duration = data.get('duration')
        if requested_duration and requested_duration != _FORCED_DURATION:
            return jsonify({
                'success': False,
                'error': (
                    f"Duration '{requested_duration}' is not supported. "
                    f"Only '{_FORCED_DURATION}' is allowed (cost control)."
                ),
            }), 400

        aspect_ratio = data.get('aspect_ratio', '16:9')
        if aspect_ratio not in _VALID_ASPECT_RATIOS:
            return jsonify({
                'success': False,
                'error': (
                    f"Invalid aspect_ratio '{aspect_ratio}'. "
                    f"Allowed: {', '.join(sorted(_VALID_ASPECT_RATIOS))}"
                ),
            }), 400

        client_resolution = data.get('resolution', '720p')
        if client_resolution and client_resolution != '720p':
            logger.warning(
                f"Client sent resolution={client_resolution!r} — "
                "ignoring, forcing 720p (cost control)"
            )
        resolution = '720p'

        generate_audio = bool(data.get('generate_audio', False))
        prompt_id      = data.get('prompt_id')

        prompt_obj = None
        if prompt_id:
            prompt_obj = Prompt.query.filter_by(
                id=prompt_id, user_id=current_user_id
            ).first()
            if not prompt_obj:
                logger.warning(
                    f"Prompt id={prompt_id} not found for user={current_user_id}"
                )

        if not prompt_obj:
            prompt_data = {
                'user_id': current_user_id,
                'original_prompt': prompt_text,
                'optimized_prompt': prompt_text,
            }
            if has_prompt_source_type_column():
                prompt_data['source_type'] = 'video'
            prompt_obj = Prompt(**prompt_data)
            db.session.add(prompt_obj)
            db.session.flush()

        video = Video(
            user_id=current_user_id,
            prompt_id=prompt_obj.id,
            aspect_ratio=aspect_ratio,
            duration=_FORCED_DURATION,
            resolution=resolution,
            generate_audio=False,
            status='pending',
            provider='leonardo',
            model_name='seedance-1.0-lite',
        )
        db.session.add(video)
        db.session.commit()

        logger.info(
            f"Video record created: id={video.id}, user={current_user_id}, "
            f"aspect={aspect_ratio}, audio_requested={generate_audio}"
        )

        try:
            service = LeonardoVideoService()
            result  = service.generate_video(
                prompt=prompt_text,
                aspect_ratio=aspect_ratio,
                generate_audio=generate_audio,
            )

            if not result or not isinstance(result, dict):
                raise RuntimeError("Service returned invalid result")

            if not result.get('request_id'):
                raise RuntimeError("Service did not return request_id")

            video.provider_request_id = result['request_id']
            video.model_name          = result.get('model_name', 'unknown')
            video.generate_audio      = result.get('audio_enabled', False)
            video.status              = 'processing'
            db.session.commit()

            logger.info(
                f"Leonardo job submitted: video_id={video.id}, "
                f"model={result.get('model_name')}, audio={result.get('audio_enabled')}, "
                f"generationId={result['request_id']}"
            )

            return jsonify({
                'success':      True,
                'message':      'Video generation submitted',
                'video_id':     video.id,
                'status':       video.status,
                'audio_notice': result.get('audio_notice'),
            }), 200

        except Exception as gen_err:
            video.status        = 'failed'
            video.error_message = str(gen_err)
            db.session.commit()

            logger.error(
                f"Leonardo submission failed: video_id={video.id} — {gen_err}"
            )
            return jsonify({
                'success':   False,
                'error':     'Failed to submit video generation request',
                'message':   str(gen_err),
                'video_id':  video.id,
                'status':    'failed',
            }), 500

    except Exception as exc:
        db.session.rollback()
        logger.error(f"Unexpected error in generate_video: {exc}")
        return jsonify({
            'success': False,
            'error':   'Failed to process request',
            'message': str(exc),
        }), 500


@videos_bp.route('/generate/<int:video_id>/status', methods=['GET'])
@user_required
def get_generation_status(video_id):
    """Return current generation status, refreshing from Leonardo if in-flight.

    For any video whose status is 'pending' or 'processing' and has a stored
    ``provider_request_id``, this endpoint queries Leonardo for the latest
    state and persists any changes before responding.

    Returns::

        {
            "success":       true,
            "video_id":      int,
            "status":        "pending" | "processing" | "completed" | "failed",
            "video_url":     str | null,
            "thumbnail_url": str | null,
            "error_message": str | null,
            "progress":      int (0–100),
            "created_at":    ISO-8601 string
        }
    """
    try:
        current_user_id = get_current_user_id()
        if not current_user_id:
            return jsonify({'success': False, 'error': 'Unauthorized'}), 401
        video = Video.query.filter_by(id=video_id, user_id=current_user_id).first()

        if not video:
            return jsonify({'success': False, 'error': 'Video not found'}), 404

        if video.status in ('pending', 'processing') and video.provider_request_id:
            try:
                service = LeonardoVideoService()
                result  = service.check_video_status(video.provider_request_id)

                if not result or not isinstance(result, dict):
                    logger.warning(f"Invalid result from check_video_status: {result}")
                    result = {}

                new_status = result.get('status')

                changed = False
                if new_status and new_status != video.status:
                    video.status = new_status
                    changed = True

                video_url = result.get('video_url')
                if video_url and video.video_url != video_url:
                    video.video_url = video_url
                    changed = True

                thumbnail_url = result.get('thumbnail_url')
                if thumbnail_url and video.thumbnail_url != thumbnail_url:
                    video.thumbnail_url = thumbnail_url
                    changed = True

                if result.get('error') and video.status == 'failed':
                    video.error_message = result['error']
                    changed = True

                if changed:
                    db.session.commit()
                    logger.debug(
                        f"Video id={video_id} status updated → {video.status}"
                    )

            except Exception as poll_err:
                logger.warning(
                    f"Could not refresh Leonardo status for video_id={video_id}: {poll_err}"
                )

        _progress_map = {
            'pending':    10,
            'processing': 55,
            'completed':  100,
            'failed':     0,
        }

        return jsonify({
            'success':       True,
            'video_id':      video.id,
            'status':        video.status,
            'video_url':     video.video_url,
            'thumbnail_url': video.thumbnail_url,
            'error_message': video.error_message,
            'progress':      _progress_map.get(video.status, 0),
            'created_at':    video.created_at.isoformat() if video.created_at else None,
        }), 200

    except Exception as exc:
        logger.error(f"Error in get_generation_status(video_id={video_id}): {exc}")
        return jsonify({
            'success': False,
            'error':   'Failed to fetch video status',
            'message': str(exc),
        }), 500


@videos_bp.route('', methods=['GET'])
@user_required
def get_videos():
    """Return a paginated list of the current user's videos.

    Query params:
        page      — page number, default 1
        per_page  — items per page, default 10, max 100
        status    — optional status filter
    """
    try:
        current_user_id = get_current_user_id()
        if not current_user_id:
            return jsonify({'success': False, 'error': 'Unauthorized'}), 401
        page         = request.args.get('page', 1, type=int)
        per_page     = min(request.args.get('per_page', 10, type=int), 100)
        status_filter = request.args.get('status')

        query = Video.query.filter_by(user_id=current_user_id)
        if status_filter:
            query = query.filter_by(status=status_filter)

        pagination = (
            query.order_by(desc(Video.created_at))
                 .paginate(page=page, per_page=per_page, error_out=False)
        )

        return jsonify({
            'success': True,
            'videos':  videos_schema.dump(pagination.items),
            'pagination': {
                'page':     pagination.page,
                'per_page': pagination.per_page,
                'total':    pagination.total,
                'pages':    pagination.pages,
                'has_next': pagination.has_next,
                'has_prev': pagination.has_prev,
            },
        }), 200

    except Exception as exc:
        logger.error(f"Error in get_videos: {exc}")
        return jsonify({
            'success': False,
            'error':   'Failed to fetch videos',
            'message': str(exc),
        }), 500


@videos_bp.route('/<int:id>', methods=['GET'])
@user_required
def get_video(id):
    """Return a single video record with its associated prompt data."""
    try:
        current_user_id = get_current_user_id()
        if not current_user_id:
            return jsonify({'success': False, 'error': 'Unauthorized'}), 401
        video           = Video.query.get(id)

        if not video:
            return jsonify({'success': False, 'error': 'Video not found'}), 404
        if video.user_id != current_user_id:
            return jsonify({'success': False, 'error': 'Permission denied'}), 403

        return jsonify({'success': True, 'video': video_schema.dump(video)}), 200

    except Exception as exc:
        logger.error(f"Error in get_video(id={id}): {exc}")
        return jsonify({
            'success': False,
            'error':   'Failed to fetch video',
            'message': str(exc),
        }), 500


@videos_bp.route('/<int:id>', methods=['DELETE'])
@user_required
def delete_video(id):
    """Delete a video record. Returns 204 No Content on success."""
    try:
        current_user_id = get_current_user_id()
        if not current_user_id:
            return jsonify({'success': False, 'error': 'Unauthorized'}), 401
        video           = Video.query.get(id)

        if not video:
            return jsonify({'success': False, 'error': 'Video not found'}), 404
        if video.user_id != current_user_id:
            return jsonify({'success': False, 'error': 'Permission denied'}), 403

        db.session.delete(video)
        db.session.commit()

        logger.info(f"Video deleted: id={id}, user={current_user_id}")
        return '', 204

    except Exception as exc:
        db.session.rollback()
        logger.error(f"Error in delete_video(id={id}): {exc}")
        return jsonify({
            'success': False,
            'error':   'Failed to delete video',
            'message': str(exc),
        }), 500


@videos_bp.route('/<int:id>/retry', methods=['POST'])
@user_required
def retry_video_generation(id):
    """Re-submit a failed video generation.

    Resets the Video record and re-submits to Leonardo using the original
    prompt and aspect ratio. Only videos in 'failed' state can be retried.
    """
    try:
        current_user_id = get_current_user_id()
        if not current_user_id:
            return jsonify({'success': False, 'error': 'Unauthorized'}), 401
        video           = Video.query.get(id)

        if not video:
            return jsonify({'success': False, 'error': 'Video not found'}), 404
        if video.user_id != current_user_id:
            return jsonify({'success': False, 'error': 'Permission denied'}), 403
        if video.status != 'failed':
            return jsonify({
                'success':        False,
                'error':          'Can only retry failed videos',
                'current_status': video.status,
            }), 400

        video.status              = 'pending'
        video.video_url           = None
        video.thumbnail_url       = None
        video.provider_request_id = None
        video.error_message       = None
        db.session.commit()

        prompt_text = (
            (video.prompt.optimized_prompt or video.prompt.original_prompt)
            if video.prompt
            else 'Generate video'
        )
        aspect_ratio = video.aspect_ratio or '16:9'

        try:
            service = LeonardoVideoService()
            result  = service.generate_video(
                prompt=prompt_text,
                aspect_ratio=aspect_ratio,
                generate_audio=bool(video.generate_audio),  # preserve original intent
            )

            if not result or not isinstance(result, dict):
                raise RuntimeError("Service returned invalid result")

            if not result.get('request_id'):
                raise RuntimeError("Service did not return request_id")

            video.provider_request_id = result['request_id']
            video.model_name          = result.get('model_name', 'unknown')
            video.generate_audio      = result.get('audio_enabled', False)
            video.status              = 'processing'
            db.session.commit()

            logger.info(
                f"Video retry submitted: id={id}, "
                f"model={result.get('model_name')}, "
                f"generationId={result['request_id']}"
            )

            return jsonify({
                'success':  True,
                'message':  'Video generation retry submitted',
                'video_id': video.id,
                'status':   video.status,
            }), 200

        except Exception as gen_err:
            video.status        = 'failed'
            video.error_message = str(gen_err)
            db.session.commit()

            logger.error(f"Video retry failed: id={id} — {gen_err}")
            return jsonify({
                'success': False,
                'error':   'Retry submission failed',
                'message': str(gen_err),
            }), 500

    except Exception as exc:
        db.session.rollback()
        logger.error(f"Error in retry_video_generation(id={id}): {exc}")
        return jsonify({
            'success': False,
            'error':   'Failed to retry video generation',
            'message': str(exc),
        }), 500
