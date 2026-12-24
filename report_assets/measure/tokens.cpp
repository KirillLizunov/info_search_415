// Измеряется токенизация чистого текста и подсчёт токенов. Файловые операции вне таймера.
#include "src/ir/engine.h"
#include <ctime>
static double elapsed(){
    timespec t{}; clock_gettime(CLOCK_MONOTONIC,&t);
    return t.tv_sec+1e-9*t.tv_nsec;
}
static void count(const char*,void* p){++*static_cast<size_t*>(p);}
int main(){
    using namespace ir;
    File f;f.open("data/corpus/texts.tsv","rb");
    Vec<char> line;char error[512]={};
    if(!ir_normalizer_init("lab03/abbrevs.txt",nullptr,error,sizeof error))return 1;
    size_t tokens=0,bytes=0,n=0;
    double seconds=0;
    std::puts("documents,text_bytes,tokens,seconds");
    while(ir::read_line(f.fp,line,64*1048576)){
        char *txt=std::strchr(line.data,'\t');
        if(!txt)return 2;
        char *end=std::strchr(++txt,'\t');
        if(!end)return 2;
        *end=0;
        bytes+=end-txt;
        double t=elapsed();
        if(!ir_tokenize(txt,count,&tokens,error,sizeof error))return 3;
        seconds+=elapsed()-t;
        ++n;
        if(n==100 || n==1000 || n==10000 || n==100000)
            std::printf("%zu,%zu,%zu,%.9f\n",n,bytes,tokens,seconds);
    }
    std::printf("%zu,%zu,%zu,%.9f\n",n,bytes,tokens,seconds);
}
