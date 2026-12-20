"""Experimental single-sandbox journal used by runner; not a security boundary."""
import json
import os
import re
import stat

MARKER = 'active.json'

class Journal:
    def __init__(self, dirfd, fd, identity):
        self.dirfd, self.fd, self.identity = dirfd, fd, identity

    def finish_after_observed_cleanup(self):
        # Caller must have independently observed cleanup; this is not proof.
        current = os.stat(MARKER, dir_fd=self.dirfd, follow_symlinks=False)
        if (not stat.S_ISREG(current.st_mode) or
                (current.st_dev, current.st_ino) != self.identity):
            raise RuntimeError('journal marker changed')
        os.unlink(MARKER, dir_fd=self.dirfd)
        os.fsync(self.dirfd)

    def close(self):
        # Closing never clears an unresolved marker.
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        if self.dirfd is not None:
            os.close(self.dirfd)
            self.dirfd = None

def reserve(directory, name):
    if not isinstance(name, str) or not re.fullmatch(r'hp-[0-9a-f]{16}', name):
        raise ValueError('invalid sandbox name')
    if not hasattr(os, 'O_DIRECTORY') or not hasattr(os, 'O_NOFOLLOW'):
        raise RuntimeError('required open flags unavailable')
    dirfd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    fd = None
    try:
        info = os.fstat(dirfd)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise RuntimeError('journal directory is not private')
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open(MARKER, flags, 0o600, dir_fd=dirfd)
        identity = os.fstat(fd)
        data = (json.dumps({'version': 1, 'sandbox': name}) + '\n').encode('ascii')
        while data:
            written = os.write(fd, data)
            if written <= 0:
                raise RuntimeError('journal write failed')
            data = data[written:]
        os.fsync(fd)
        os.fsync(dirfd)
        return Journal(dirfd, fd, (identity.st_dev, identity.st_ino))
    except BaseException:
        if fd is not None:
            os.close(fd)
        os.close(dirfd)
        # If created, the marker remains: never infer that work did not start.
        raise

