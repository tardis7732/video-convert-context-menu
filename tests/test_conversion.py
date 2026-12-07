from pathlib import Path
import subprocess
import tempfile
import unittest

import convert_video as tool


class ConversionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ffmpeg = tool.binary('ffmpeg')
        cls.temp = tempfile.TemporaryDirectory(prefix='video-context-menu-test-')
        cls.folder = Path(cls.temp.name)
        cls.source = cls.folder / 'sample video.mp4'
        subprocess.run([cls.ffmpeg, '-v', 'error', '-f', 'lavfi', '-i',
                        'testsrc2=size=64x48:rate=24:duration=0.25', '-c:v', 'libx265',
                        '-pix_fmt', 'yuv420p10le', '-x265-params', 'log-level=error',
                        str(cls.source)], check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def converter(self, profile):
        cls, strings = tool.PROFILES[profile]
        obj = cls(self.source, lambda *args: None)
        obj.text = strings['en']
        return obj

    def test_prores_profile_and_duplicate_names(self):
        first = self.converter('prores').run()
        second = self.converter('prores').run()
        self.assertNotEqual(first, second)
        self.assertTrue(first.is_file())
        stream = tool.probe(second)['streams'][0]
        self.assertEqual((stream['codec_name'], stream['profile'], stream['pix_fmt']),
                         ('prores', 'HQ', 'yuv422p10le'))
        self.assertEqual(int(stream['nb_frames']), 6)
        self.assertEqual(stream['avg_frame_rate'], '24/1')
        subprocess.run([self.ffmpeg, '-v', 'error', '-i', str(first), '-f', 'null', '-'],
                       check=True, capture_output=True)

    def test_png16_frames_and_no_sidecars(self):
        first = self.converter('png').run()
        second = self.converter('png').run()
        self.assertNotEqual(first, second)
        for output in (first, second):
            self.assertEqual(sorted(p.name for p in output.iterdir()),
                             [f'frame.{i:06d}.png' for i in range(1, 7)])
            stream = tool.probe(output / 'frame.000001.png')['streams'][0]
            self.assertEqual(stream['pix_fmt'], 'rgb48be')
            self.assertEqual((stream['width'], stream['height']), (64, 48))
            subprocess.run([self.ffmpeg, '-v', 'error', '-i', str(output / 'frame.%06d.png'),
                            '-f', 'null', '-'], check=True, capture_output=True)

    def test_cancelled_job_does_not_create_output(self):
        converter = self.converter('png')
        converter.cancel()
        with self.assertRaises(tool.Cancelled):
            converter.run()


if __name__ == '__main__':
    unittest.main()
