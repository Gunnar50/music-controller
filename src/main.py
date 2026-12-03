from http import HTTPStatus

import flask
from google.appengine.api import wrap_wsgi_app
import securescaffold
import werkzeug

from utils import constants
from utils import exceptions


def create_app_from_scaffold():
  flask_app = securescaffold.create_app(__name__)
  # Ensure auto-escaping is always enabled
  flask_app.jinja_env.autoescape = True
  flask_app.wsgi_app = wrap_wsgi_app(flask_app.wsgi_app)
  if constants.IS_LOCAL:
    flask_app.talisman.force_https = False
    flask_app.csrf._csrf_secure = False
  # Always enable CSRF (even when testing)
  flask_app.csrf._csrf_disable = False
  return flask_app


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
  from api import room as room_apis
  from api import spotify as spotify_apis
  from views import pages

  flask_app.register_blueprint(room_apis.ROUTES)
  flask_app.register_blueprint(spotify_apis.ROUTES)
  flask_app.register_blueprint(pages.ROUTES)


app = create_app_from_scaffold()
register_routes(app)
register_error_handlers(app)


@app.before_request
def redirect_without_trailing_slash() -> werkzeug.Response | None:
  if flask.request.path != '/' and flask.request.path.endswith('/'):
    return flask.redirect(
      flask.request.path.rstrip('/'), code=HTTPStatus.MOVED_PERMANENTLY
    )

  return None
