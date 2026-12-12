def post_worker_init(worker):
    from restock.services.checker import start_background_checker

    start_background_checker(worker.wsgi)
