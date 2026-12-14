"""Commands: driving ports for the use cases that change something.

A command changes the sessions or their history, and returns at most what the
caller needs to reply: JoinQueue returns the member's place in the queue,
ExtendSession the session's new end, and AdvanceSession what members must be
told.
"""
