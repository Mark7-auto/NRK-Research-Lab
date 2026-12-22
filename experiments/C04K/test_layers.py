import unittest
from render import *
class Tests(unittest.TestCase):
    def test_fixed_background(self):
        # Fixed red donor behind a black opaque foreground. Camera moves, then returns.
        points=T([[0,0,1],[0,0,2]])
        colors=T([[0,0,0],[0,0,220]])
        k=T([[40,0,32.5],[0,40,10.5],[0,0,1]])
        def draw(x):
            return raster(points,colors,T([0,1]),T([0,1]),T([1,1]),k,torch.eye(3,device=device),T([x,0,0]),21,65)
        a=draw(0)
        self.assertEqual(a[1][10,32],1)
        self.assertEqual(a[2][10,32],0)
        self.assertTrue(np.isinf(a[1][10,31]))
        for x in (.1,.2,.3,.2,.1):
            c,d,t=draw(x)
            u=round(32-20*x)
            self.assertEqual(d[10,u],2)
            self.assertEqual(t[10,u],1)
            self.assertEqual(c[10,u,2],220)
        for c,d in zip(a,draw(0)):np.testing.assert_array_equal(c,d)
    def test_layer(self):
        z=np.ones((60,80),np.float32)
        z[:,40:]=3
        im=np.zeros((60,80,3),np.uint8);im[:,40:]=200
        z[20,39:42]=0;z[25,58]=0
        d,c,m=fill(z,im)
        self.assertEqual(m.sum(),1)
        self.assertEqual(d[25,58],3)
        self.assertEqual(d[20,40],0)
        np.testing.assert_array_equal(c[m==0],im[m==0])
    def test_no_black_hole(self):
        z=np.ones((32,32),np.float32)
        im=np.full((32,32,3),180,np.uint8);im[14:16,14:16]=0
        d,c,m=fill(z,im)
        self.assertEqual(m.sum(),0)
        np.testing.assert_array_equal(c,im)
if __name__=='__main__':unittest.main()
