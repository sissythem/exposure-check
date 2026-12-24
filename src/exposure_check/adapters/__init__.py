"""Code that reads files and talks to the model server, around the core.

`files` opens each file safely, and reads the draft. `supervisor` hands an open
file to a `worker` process, which sets itself `limits` and reads the file.
`ollama` reads a draft with a model served by Ollama on this machine.
"""
