import os
from flask import Flask
import logging
from dotenv import load_dotenv
from auth import check_safe_to_start, init_auth
from models import db
from routes import init_routes
from config import Config

load_dotenv()

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    # Use environment variables for configuration. A testing config keeps its own
    # settings, so tests can never reach a real database through DATABASE_URL.
    if not app.config.get('TESTING'):
        local = os.environ.get('LOCAL_DEV') == '1'
        app.config['LOCAL_DEV'] = local
        app.config['APP_PASSWORD'] = os.environ.get('APP_PASSWORD')
        app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or ('dev_key' if local else None)
        app.config['SESSION_COOKIE_SECURE'] = not local
        app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///sales_tracker.db')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    check_safe_to_start(app)
    
    # Configure logging
    logging.basicConfig(level=logging.DEBUG if app.config.get('LOCAL_DEV') else logging.INFO)
    
    # Initialize extensions
    db.init_app(app)
    
    # Register routes
    init_auth(app)
    init_routes(app)
    
    # Create database tables
    with app.app_context():
        try:
            db.create_all()
            app.logger.info("Database tables created successfully")
        except Exception as e:
            app.logger.error(f"Error creating database tables: {str(e)}")
    
    return app

if __name__ == '__main__':
    app = create_app()
    app.run(host='127.0.0.1', port=5007)
