// Изолированный опыт над positions.ir. Читает файл только для чтения.
// Контейнер и обе функции кодека берутся из проекта. В рабочий индекс не пишет.
#include "src/ir/engine.h"
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <ctime>
#include <cassert>
using namespace ir;
using U = unsigned long long;
double now_s(){
    timespec t{}; clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec + 1e-9*t.tv_nsec;
}
U word(const unsigned char *p){ U v; std::memcpy(&v,p,8);return v; }
struct Block {size_t start, n, begin, end;};
struct Group {U terms=0, raw=0, vb=0;};
static int band(size_t n) {return n<=5 ? 1 : n<=100 ? 2 : 3;}
static U unpack(const unsigned char* data, size_t end, size_t &i, U previous, bool first) {
    uint32_t step=vb_decode(data,end,i), delta=vb_decode(data,end,i);
    U doc=first ? step : (previous>>32)+step;
    U pos=first || step ? delta : uint32_t(previous)+U(delta);
    return (doc<<32)|pos;
}
static U traverse(const Vec<Block>& blocks, const unsigned char *raw, const Vec<unsigned char>& packed, bool vb,int group) {
    U sum=0;
    for(size_t t=0;t<blocks.size;++t){
        const auto &b=blocks[t];
        if(group && band(b.n)!=group)continue;
        size_t cursor=b.begin;
        U prev=0;
        for(size_t j=0;j<b.n;++j){
            prev=vb?unpack(packed.data,b.end,cursor,prev,j==0):word(raw+8*(b.start+j));
            sum=(sum^prev)*1099511628211ULL;
        }
        if(vb)assert(cursor==b.end);
    }
    return sum;
}
int main(int argc,char **argv){
    if(argc!=2)return 1;
    FILE *f=std::fopen(argv[1],"rb"); assert(f);
    struct stat s{}; if(fstat(fileno(f),&s)!=0)return 1;
    size_t sz=s.st_size;
    auto p=(const unsigned char*)mmap(nullptr,sz,PROT_READ,MAP_PRIVATE,fileno(f),0);
    assert(p!=MAP_FAILED&&sz>=40&&!std::memcmp(p,"MAICOOR2",8));
    Vec<Block> blocks;
    size_t at=40, nterms=word(p+24), npos=word(p+32),total=0;
    for(size_t i=0;i<nterms;i++){
        assert(at+8<=sz);
        size_t len=word(p+at);assert(len<=65536);
        at+=8+len;
        assert(at+16<=sz);
        size_t offset=word(p+at), count=word(p+at+8); at+=16;
        assert(offset==total && count>0 && count<=npos-total);
        blocks.push({offset,count,0,0}); total+=count;
    }
    assert(total==npos && at+total*8==sz);
    const auto *raw=p+at;
    Vec<unsigned char> packed;
    packed.reserve(total*3);
    Group g[4];
    double start=now_s();
    for(size_t i=0;i<nterms;i++){
        auto &b=blocks[i];b.begin=packed.size;
        U prev=0;
        for(size_t j=0;j<b.n;j++){
            U v=word(raw+(b.start+j)*8);
            assert(!j||v>prev);
            uint32_t d=uint32_t((v>>32)-(prev>>32));
            vb_encode(d,packed);
            vb_encode((!j||d)?uint32_t(v):uint32_t(v)-uint32_t(prev),packed);
            prev=v;
        }
        b.end=packed.size;
        for(int k=0;k<4;k++)if(!k||k==band(b.n)){
            g[k].terms++;g[k].raw+=b.n*8;g[k].vb+=b.end-b.begin;
        }
    }
    double elapsed=now_s()-start;
    for(size_t i=0;i<nterms;i++){
        auto &b=blocks[i];U prev=0;size_t cursor=b.begin;
        for(size_t j=0;j<b.n;j++){
            prev=unpack(packed.data,b.end,cursor,prev,j==0);
            assert(prev==word(raw+8*(b.start+j)));
        }
        assert(cursor==b.end);
    }
    std::printf("{\"positions_checked\":%zu,\"encode_s\":%.6f,\"groups\":[",total,elapsed);
    for(int k=0;k<4;k++){
        if(k)std::putchar(',');
        std::printf("{\"group\":%d,\"terms\":%llu,\"raw\":%llu,\"vb\":%llu,\"ms\":[",k,g[k].terms,g[k].raw,g[k].vb);
        for(int rep=0;rep<4;rep++){
            double ms[2];U hash[2];
            for(int j=0;j<2;j++){
                int mode=j^(rep%2);double t=now_s();
                hash[mode]=traverse(blocks,raw,packed,mode,k);
                ms[mode]=(now_s()-t)*1e3;
            }
            assert(hash[0]==hash[1]);
            if(rep)std::printf("%s[%.6f,%.6f]",rep==1?"":",",ms[0],ms[1]);
        }
        std::printf("]}");std::fflush(stdout);
    }
    std::puts("]}");munmap((void*)p,sz);std::fclose(f);
}
