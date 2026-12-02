import flask

from utils.room_manager import room_manager

ROUTES = flask.Blueprint('room_views', __name__)


@ROUTES.route('/')
def index():
  # If the user is already in a room, send them back to it
  room_code = flask.session.get('active_room')
  user_id = flask.session.get('user_id')
  room = room_manager.get_room(room_code) if room_code else None
  if room is not None and room.get_user(user_id) is not None:
    return flask.redirect(flask.url_for('room_views.room', room_code=room_code))
  return flask.render_template('index.html', mode='home', room_code='')


@ROUTES.route('/create')
def create_room():
  return flask.render_template('index.html', mode='create', room_code='')


@ROUTES.route('/join')
def join_room():
  room_code = flask.request.args.get('code', '').upper()
  return flask.render_template('index.html', mode='join', room_code=room_code)


@ROUTES.route('/room/<string:room_code>')
def room(room_code: str):
  room = room_manager.get_room(room_code)
  if room is None:
    flask.session.pop('active_room', None)
    return flask.redirect(flask.url_for('room_views.index'))

  user_id = flask.session.get('user_id')
  user = room.get_user(user_id) if user_id else None
  if user is None:
    return flask.redirect(
      flask.url_for('room_views.join_room', code=room.room_code)
    )

  return flask.render_template(
    'room.html',
    room_code=room.room_code,
    username=user.username,
    is_host=room.host_id == user_id,
  )
