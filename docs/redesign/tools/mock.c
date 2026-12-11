/* mock: draw design mockups with the cartridge's own fonts. Commands on stdin, one per line. */
#include "cart.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define W 250
#define H 122
#define ST 32
static uint8_t bits[ST*H]; static cart_t c;
static void px(int x,int y,int v){ if(x<0||y<0||x>=W||y>=H)return; uint8_t m=0x80>>(x&7); if(v==2) bits[y*ST+x/8]^=m; else if(v) bits[y*ST+x/8]|=m; else bits[y*ST+x/8]&=~m; }
static cart_fb_t fb={bits,ST,W,H};
static int sw(int st,int b,const char*s){ return cart_draw_str(&c,st,b,0,0,0,s); }
static int base(int st,int top){ int lh=cart_font_line_height(&c,st); return top+lh-lh/4; }
static void fit(int st,int b,int x,int bs,int maxw,const char*s){
  char t[512]; snprintf(t,sizeof t,"%s",s);
  if(sw(st,b,t)>maxw){ int n=strlen(t); while(n>0){ t[--n]=0; char u[520]; snprintf(u,sizeof u,"%s...",t); if(sw(st,b,u)<=maxw){strcpy(t,u);break;} } }
  cart_draw_str(&c,st,b,&fb,x,bs,t);
}
/* word wrap; "- " lines get a bullet and hanging indent; returns y after last line */
static int wrap(int st,int b,int x,int y,int w,int h,const char*s,int draw){
  int lh=cart_font_line_height(&c,st); char line[512]; const char*p=s; int ind=0;
  if(!strncmp(p,"- ",2)){ if(draw){ for(int yy=0;yy<3;yy++)for(int xx=0;xx<3;xx++)px(x+1+xx,y+lh/2-1+yy,1);} ind=8; p+=2; }
  while(*p){
    int n=0,last=-1; line[0]=0;
    while(p[n]){ if(p[n]==' ') { char t[512]; memcpy(t,p,n); t[n]=0; if(sw(st,b,t)>w-ind) break; last=n; } n++; }
    if(!p[n]){ char t[512]; strcpy(t,p); if(sw(st,b,t)>w-ind && last>0) n=last; }
    else if(last>0) n=last;
    memcpy(line,p,n); line[n]=0;
    if(y+lh>y+h+1000) break;
    if(draw) cart_draw_str(&c,st,b,&fb,x+ind,base(st,y),line);
    y+=lh; p+=n; while(*p==' ')p++;
  }
  return y;
}
int main(int argc,char**argv){
  FILE*f=fopen(argv[1],"rb"); fseek(f,0,SEEK_END); long n=ftell(f); rewind(f); uint8_t*rom=malloc(n); fread(rom,1,n,f); fclose(f);
  if(cart_open(&c,rom,n,1)){fprintf(stderr,"cart\n");return 1;}
  char ln[2048];
  while(fgets(ln,sizeof ln,stdin)){
    ln[strcspn(ln,"\n")]=0; char cmd[16]; int a,b,x,y,w,h,k=0; if(sscanf(ln,"%15s%n",cmd,&k)<1)continue; char*r=ln+k; if(*r==' ')r++;
    if(!strcmp(cmd,"new")) memset(bits,0,sizeof bits);
    else if(!strcmp(cmd,"lh")){ for(int s=0;s<6;s++) printf("%d ",cart_font_line_height(&c,s)); printf("\n"); }
    else if(!strcmp(cmd,"save")){ FILE*o=fopen(r,"wb"); fprintf(o,"P4\n256 %d\n",H); fwrite(bits,1,sizeof bits,o); fclose(o); }
    else if(!strcmp(cmd,"text")){ int m; sscanf(r,"%d %d %d %d %d %n",&a,&b,&x,&y,&w,&m); fit(a,b,x,base(a,y),w,r+m); }
    else if(!strcmp(cmd,"rtext")){ int m; sscanf(r,"%d %d %d %d %n",&a,&b,&x,&y,&m); int tw=sw(a,b,r+m); cart_draw_str(&c,a,b,&fb,x-tw,base(a,y),r+m); }
    else if(!strcmp(cmd,"ctext")){ int m; sscanf(r,"%d %d %d %d %n",&a,&b,&x,&y,&m); int tw=sw(a,b,r+m); cart_draw_str(&c,a,b,&fb,x-tw/2,base(a,y),r+m); }
    else if(!strcmp(cmd,"wrap")||!strcmp(cmd,"measure")){ int m; sscanf(r,"%d %d %d %d %d %d %n",&a,&b,&x,&y,&w,&h,&m); int e=wrap(a,b,x,y,w,h,r+m,cmd[0]=='w'); if(cmd[0]=='m') {printf("%d\n",e); fflush(stdout);} }
    else if(!strcmp(cmd,"width")){ int m; sscanf(r,"%d %d %n",&a,&b,&m); printf("%d\n",sw(a,b,r+m)); fflush(stdout); }
    else if(!strcmp(cmd,"hline")){ sscanf(r,"%d %d %d",&x,&w,&y); for(int i=x;i<=w;i++)px(i,y,1); }
    else if(!strcmp(cmd,"vline")){ sscanf(r,"%d %d %d",&x,&y,&h); for(int i=y;i<=h;i++)px(x,i,1); }
    else if(!strcmp(cmd,"rect")){ sscanf(r,"%d %d %d %d",&x,&y,&w,&h); for(int i=x;i<x+w;i++){px(i,y,1);px(i,y+h-1,1);} for(int i=y;i<y+h;i++){px(x,i,1);px(x+w-1,i,1);} }
    else if(!strcmp(cmd,"fill")){ sscanf(r,"%d %d %d %d",&x,&y,&w,&h); for(int j=y;j<y+h;j++)for(int i=x;i<x+w;i++)px(i,j,1); }
    else if(!strcmp(cmd,"inv")){ sscanf(r,"%d %d %d %d",&x,&y,&w,&h); for(int j=y;j<y+h;j++)for(int i=x;i<x+w;i++)px(i,j,2); }
  }
}
