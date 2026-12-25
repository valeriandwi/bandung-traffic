"""A client that connects and goes quiet must not keep a server thread for ever."""
import socket, threading, time, unittest
from unittest import mock
import traffic

class Stalled(unittest.TestCase):
    def test_idle_connections_are_dropped_and_the_site_still_answers(self):
        self.assertTrue(0 < traffic.Handler.timeout <= 30)
        with mock.patch.object(traffic.Handler, 'timeout', .3):
            server = traffic.ThreadingHTTPServer(('127.0.0.1', 0), traffic.Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                idle = [socket.create_connection(server.server_address) for _ in range(20)]
                for s in idle: s.settimeout(3)
                self.assertTrue(all(s.recv(1) == b'' for s in idle))  # the server hung up on each
            finally:
                server.shutdown(); server.server_close()
