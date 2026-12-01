import os

import flask

from api import room as room_apis
from api import spotify as spotify_apis
from utils import exceptions
from views import pages


def register_error_handlers(flask_app: flask.Flask) -> None:
  @flask_app.errorhandler(exceptions.MusicControllerHttpException)
  def handle_http_exception(
    error: exceptions.MusicControllerHttpException,
  ) -> tuple[flask.Response, int]:
    return flask.jsonify(
      {
        'code': error.code,
        'name': error.name,
        'description': error.description,
      }
    ), int(error.code or 500)


def register_routes(flask_app: flask.Flask) -> None:
  flask_app.register_blueprint(room_apis.ROUTES)
  flask_app.register_blueprint(spotify_apis.ROUTES)
  flask_app.register_blueprint(pages.ROUTES)


def create_app() -> flask.Flask:
  flask_app = flask.Flask(__name__)
  settings_file = os.environ.get('FLASK_SETTINGS_FILENAME', 'settings_dev.py')
  flask_app.config.from_pyfile(settings_file)
  register_routes(flask_app)
  register_error_handlers(flask_app)
  return flask_app


app = create_app()
