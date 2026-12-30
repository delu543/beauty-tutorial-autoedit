#include <stdint.h>
// Per-pixel coverage for straight RGBA assets over a full-range RGB raster.
void over(uint8_t* raster,int stride,int left,int y,const uint8_t* decal,int dw,int dh,int valid,int opacity){
 for(int j=0;j<dh;j++){
  uint8_t* restrict d=raster+(y+j)*stride+3*left;
  const uint8_t * restrict s=decal+4*j*dw;
  for(int i=0;i<valid;i++,s+=4,d+=3){
   unsigned a=(s[3]*opacity+127)/255;
   if(!a)continue;
   for(int k=0;k<3;k++)d[k]=(d[k]*(255-a)+s[k]*a+127)/255;
  }
 }
}
