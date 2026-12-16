"""Encoding sensitivity test, identical renderer and trajectory."""
import renderer as R
import sys
original=R.B.build_ffmpeg_cmd
def quality(*args):
    cmd=original(*args)
    cmd[cmd.index('-crf')+1]='12'
    cmd[-1:-1]=['-bf','0']
    return cmd
if __name__=='__main__':
    R.B.build_ffmpeg_cmd=quality
    R.generate(R.OUT/sys.argv[1])
