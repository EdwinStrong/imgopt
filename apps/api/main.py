"""Local entry point. Lambda uses run.sh with the app factory instead."""

from imgopt.adapters.inbound.http.app import create_app

app = create_app()
