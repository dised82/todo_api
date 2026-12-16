import atexit

from ..data.conn import Connexion

# the ONE shared connection of the app: every module imports this object
# (a module runs only once, so this creates a single pool)
conn = Connexion()

# close the pool at normal program exit, BEFORE interpreter finalization
# (pass the function itself, no parentheses: atexit calls it later)
atexit.register(conn.pool.stop)
