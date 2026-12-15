"""AI Security Lab: a deliberately vulnerable, local-only training application.

Everything a learner attacks in this package is a mock that lives inside the
package. Nothing here sends email, opens sockets, runs shell commands, or reads
files outside the lab data directory. See SECURITY.md for the full statement.
"""

__version__ = "0.1.0"
