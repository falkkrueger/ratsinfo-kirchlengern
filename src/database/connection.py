"""
PostgreSQL Database Connection Manager
"""

import os
from typing import Optional, Any
from contextlib import contextmanager
import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import SimpleConnectionPool
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class DatabaseConnection:
    """
    Manages PostgreSQL connection for OParl data
    
    Environment variables:
    - DB_HOST (default: localhost)
    - DB_PORT (default: 5432)
    - DB_NAME (default: ratsinfo)
    - DB_USER (default: ratsinfo)
    - DB_PASSWORD (default: ratsinfo)
    """
    
    _instance = None
    _pool = None
    
    def __new__(cls, *args, **kwargs):
        """Singleton pattern - ensures only one connection pool exists"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        database: Optional[str] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
        min_connections: int = 1,
        max_connections: int = 10
    ):
        if self._pool is not None:
            return
            
        self.host = host or os.getenv('DB_HOST', 'localhost')
        self.port = port or int(os.getenv('DB_PORT', '5432'))
        self.database = database or os.getenv('DB_NAME', 'ratsinfo')
        self.user = user or os.getenv('DB_USER', 'ratsinfo')
        self.password = password or os.getenv('DB_PASSWORD', 'ratsinfo')
        
        self.min_connections = min_connections
        self.max_connections = max_connections
        
        self._init_pool()
    
    def _init_pool(self):
        """Initialize connection pool"""
        try:
            self._pool = SimpleConnectionPool(
                self.min_connections,
                self.max_connections,
                host=self.host,
                port=self.port,
                database=self.database,
                user=self.user,
                password=self.password
            )
            logger.info(f"Database pool initialized for {self.database}@{self.host}")
        except Exception as e:
            logger.error(f"Failed to initialize pool: {e}")
            raise
    
    def get_connection(self):
        """Get a connection from the pool"""
        return self._pool.getconn()
    
    def return_connection(self, conn):
        """Return a connection to the pool"""
        self._pool.putconn(conn)
    
    def close_all(self):
        """Close all connections"""
        if self._pool:
            self._pool.closeall()
            self._pool = None
            logger.info("All database connections closed")
    
    def test_connection(self) -> bool:
        """Test database connection"""
        try:
            with self.get_cursor() as cursor:
                cursor.execute("SELECT version()")
                version = cursor.fetchone()
                logger.info(f"Connected to PostgreSQL: {version[0]}")
                return True
        except Exception as e:
            logger.error(f"Connection test failed: {e}")
            return False
    
    @contextmanager
    def get_cursor(self, cursor_factory=RealDictCursor):
        """Context manager for database cursor"""
        conn = None
        try:
            conn = self.get_connection()
            cursor = conn.cursor(cursor_factory=cursor_factory)
            yield cursor
            conn.commit()
        except Exception as e:
            if conn:
                conn.rollback()
            raise e
        finally:
            if conn:
                self.return_connection(conn)
    
    def execute(self, query: str, params: tuple = ()) -> list:
        """Execute a SELECT query and return results"""
        with self.get_cursor() as cursor:
            cursor.execute(query, params)
            return cursor.fetchall()
    
    def execute_one(self, query: str, params: tuple = ()) -> Optional[dict]:
        """Execute a SELECT query and return first result"""
        with self.get_cursor() as cursor:
            cursor.execute(query, params)
            return cursor.fetchone()
    
    def insert(self, query: str, params: tuple = ()) -> int:
        """Execute INSERT and return ID"""
        with self.get_cursor() as cursor:
            cursor.execute(query, params)
            cursor.execute("SELECT LASTVAL()")
            result = cursor.fetchone()
            return result[0] if result else None
    
    def update(self, query: str, params: tuple = ()) -> int:
        """Execute UPDATE and return affected rows"""
        with self.get_cursor() as cursor:
            cursor.execute(query, params)
            return cursor.rowcount
    
    def init_schema(self, schema_file: str = "database/schema.sql") -> bool:
        """Initialize database schema from SQL file"""
        try:
            # Get absolute path
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            schema_path = os.path.join(base_dir, schema_file)
            
            if not os.path.exists(schema_path):
                logger.error(f"Schema file not found: {schema_path}")
                return False
            
            with open(schema_path, 'r') as f:
                schema_sql = f.read()
            
            conn = self.get_connection()
            try:
                cursor = conn.cursor()
                cursor.execute(schema_sql)
                conn.commit()
                logger.info("Database schema initialized successfully")
                return True
            except Exception as e:
                conn.rollback()
                logger.error(f"Schema initialization failed: {e}")
                return False
            finally:
                self.return_connection(conn)
                
        except Exception as e:
            logger.error(f"Schema initialization error: {e}")
            return False


def get_db() -> DatabaseConnection:
    """Factory function to get database connection singleton"""
    return DatabaseConnection()


if __name__ == "__main__":
    # Test connection
    db = DatabaseConnection()
    if db.test_connection():
        print("✅ Database connection successful")
        
        # Initialize schema
        if db.init_schema():
            print("✅ Schema initialized")
        else:
            print("❌ Schema initialization failed")
    else:
        print("❌ Database connection failed")
