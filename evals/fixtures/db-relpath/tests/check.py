import sys
sys.path.insert(0, "..")
import app
assert app.total() == 6, app.total()
print("OK")
