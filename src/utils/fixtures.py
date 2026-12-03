from collections.abc import Generator
import functools

import flask
from google.appengine.ext import testbed
import pytest


@pytest.fixture(autouse=True)
def test_settings(monkeypatch: pytest.MonkeyPatch) -> None:
  # Use dev settings so HTTPS redirection is disabled & secret key is set
  monkeypatch.setenv('FLASK_SETTINGS_FILENAME', 'settings_dev.py')


@pytest.fixture(autouse=True)
def mock_testbed() -> Generator[testbed.Testbed, None, None]:
  _testbed = testbed.Testbed()
  _testbed.activate()
  _testbed.init_datastore_v3_stub()
  _testbed.init_memcache_stub()
  yield _testbed
  _testbed.deactivate()


class TestClientWrapper:
  def __init__(self, test_client: 'flask.testing.FlaskClient[flask.Response]'):
    self.test_client = test_client

    # Pass through some test client things
    self.application = test_client.application

    # Wrap all test client HTTP methods
    def _wrap(func):
      @functools.wraps(func)
      def inner(*args, **kwargs):
        # Have to ignore attribute errors as Pytype thinks
        # test_client.session_transaction() is None & throws:
        #   No attribute '__exit__' on None [attribute-error]
        #   No attribute '__enter__' on None [attribute-error]
        with (
          test_client.session_transaction() as session
        ):  # pytype: disable=attribute-error
          # Add CSRF token
          if self.application.csrf._csrf_name in session:
            csrf_token = session[self.application.csrf._csrf_name]
          else:
            csrf_token = self.application.csrf._generate_token()
            session[self.application.csrf._csrf_name] = csrf_token

        # Add CSRF header (if necessary)
        if func.__name__ != 'get':
          if 'headers' in kwargs:
            headers = kwargs['headers']
          else:
            headers = {}
            kwargs['headers'] = headers
          headers[self.application.csrf._csrf_header_name] = csrf_token

        return func(*args, **kwargs)

      return inner

    self.get = _wrap(test_client.get)
    self.post = _wrap(test_client.post)
    self.put = _wrap(test_client.put)
    self.delete = _wrap(test_client.delete)


@pytest.fixture()
def test_client(
  test_settings: None,
) -> Generator[TestClientWrapper, None, None]:
  import main

  with main.app.test_client() as test_client:
    yield TestClientWrapper(test_client)
