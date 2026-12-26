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

class SlowReader(unittest.TestCase):
    def test_a_slow_reader_gets_the_whole_file(self):
        # The short limit is for the request. A slow phone must still get a big file in full.
        size = (traffic.WEB / 'maplibre-gl.js').stat().st_size
        with mock.patch.object(traffic.Handler, 'timeout', .5), mock.patch.object(traffic, "SEND_TIMEOUT", 10):
            server = traffic.ThreadingHTTPServer(('127.0.0.1', 0), traffic.Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8192)
                s.connect(server.server_address); s.settimeout(5)
                s.sendall(b'GET /maplibre-gl.js HTTP/1.0\r\nHost: 127.0.0.1:8765\r\n\r\n')
                got = b''
                while chunk := s.recv(8192):
                    got += chunk; time.sleep(.01)
                self.assertEqual(len(got.split(b'\r\n\r\n', 1)[1]), size)
            finally:
                server.shutdown(); server.server_close()
