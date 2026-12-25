from fastapi import Request


def get_queue(request: Request):
    return request.app.state.queue
