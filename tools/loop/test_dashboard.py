import os,pty,subprocess,termios,select,time,unittest,signal
from pathlib import Path
import dashboard as ui

class Dashboard(unittest.TestCase):
    def test_sizes(self):
        for size in (0,59,61,3601):
            self.assertTrue(ui.age(size))
        self.assertEqual(ui.decode('{'),{})
        self.assertIn('0 launches',ui.totals([]))

    def test_terminal(self):
        for flags in ([],['--models']):
            master,slave=pty.openpty()
            termios.tcsetwinsize(slave,(32,134))
            p=subprocess.Popen([str(Path(__file__).with_name('observe')), *flags],stdin=slave,stdout=slave,stderr=slave,env=dict(os.environ,TERM='xterm-256color'))
            def read(seconds):
                data=b''
                until=time.monotonic()+seconds
                while time.monotonic()<until and select.select([master],[],[],max(0,until-time.monotonic()))[0]:
                    data+=os.read(master,65536)
                return data
            try:
                data=read(0.8)
                self.assertIn(b'Models',data,data[-300:])
                for key in [b'2',b'/244\r',b'j\r',b' ',b'\x1b',b'o',b'3',b'\r',b'?',b'1',b'\t']:
                    os.write(master,key)
                    data+=read(.15)
                for size in [(12,48),(8,35),(26,88)]:
                    termios.tcsetwinsize(slave,size)
                    p.send_signal(signal.SIGWINCH)
                    data+=read(.15)
                os.write(master,b'q')
                data+=read(.4)
                self.assertNotIn(b'Traceback (most recent call last):\r\n  File "',data[-800:])
                self.assertEqual(p.wait(timeout=3),0,data[-400:])
                for token in [b'launches',b'Operator guide',b'Need 40']:
                    self.assertIn(token,data,token)
            finally:
                if p.poll() is None: p.kill(); p.wait()
                os.close(master)
                os.close(slave)
