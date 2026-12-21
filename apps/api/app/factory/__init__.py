"""Software factory: takes a Jira story end to end to a GitHub pull request.

intake (Jira) -> requirements -> human sign-off -> architecture -> development -> testing
-> review (loops back to development) -> pull request -> CI (one fix loop) -> Jira update.
"""
