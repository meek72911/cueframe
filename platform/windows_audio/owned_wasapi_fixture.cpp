// Original owned-process WASAPI diagnostic fixture. Source-only candidate;
// compile on actual MSVC/Windows SDK, never run on user hardware automatically.
// Microsoft API references in docs/Blood-Capture-Lease-Contract.md.
#define NOMINMAX
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <audioclientactivationparams.h>
#include <wrl.h>
#include <wrl/implements.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cwchar>
#include <cstring>
#include <limits>
#include <stdexcept>
#include <vector>

using Microsoft::WRL::ComPtr;
using Microsoft::WRL::FtmBase;
using Microsoft::WRL::RuntimeClass;
using Microsoft::WRL::RuntimeClassFlags;
using Microsoft::WRL::ClassicCom;
constexpr UINT32 rate=44100, render_frames=2*rate, capture_cap=4*rate;

static void check(HRESULT hr){if(FAILED(hr))throw hr;}
struct Handle{
    HANDLE h{};
    explicit Handle(HANDLE v):h(v){if(!h)throw HRESULT_FROM_WIN32(GetLastError());}
    ~Handle(){if(h)CloseHandle(h);}
    Handle(const Handle&)=delete;Handle& operator=(const Handle&)=delete;
};
struct ComScope{
    ComScope(){check(CoInitializeEx(nullptr,COINIT_MULTITHREADED));}
    ~ComScope(){CoUninitialize();}
};
struct ClientStop{
    IAudioClient* client{};bool started{};
    void start(){check(client->Start());started=true;}
    ~ClientStop(){if(started)client->Stop();}
};
struct CaptureGuard{
    IAudioCaptureClient* client;UINT32 frames;bool owned{true};
    void release(){owned=false;check(client->ReleaseBuffer(frames));}
    ~CaptureGuard(){if(owned)client->ReleaseBuffer(frames);}
};
static bool env_exact(const wchar_t* name,const wchar_t* value){
    wchar_t b[32]{};const DWORD n=GetEnvironmentVariableW(name,b,32);
    return n>0&&n<32&&wcscmp(b,value)==0;
}
static WAVEFORMATEX pcm_format(){
    WAVEFORMATEX f{};f.wFormatTag=WAVE_FORMAT_PCM;f.nChannels=2;f.nSamplesPerSec=rate;
    f.wBitsPerSample=16;f.nBlockAlign=4;f.nAvgBytesPerSec=rate*4;return f;
}
class OwnActivation final:public RuntimeClass<RuntimeClassFlags<ClassicCom>,FtmBase,IActivateAudioInterfaceCompletionHandler>{
public:
    Handle completed{CreateEventW(nullptr,TRUE,FALSE,nullptr)};
    AUDIOCLIENT_ACTIVATION_PARAMS params{};
    PROPVARIANT prop{};
    HRESULT result{E_PENDING};
    ComPtr<IAudioClient> client;
    OwnActivation(){
        params.ActivationType=AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK;
        params.ProcessLoopbackParams.TargetProcessId=GetCurrentProcessId();
        params.ProcessLoopbackParams.ProcessLoopbackMode=PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE;
        prop.vt=VT_BLOB;prop.blob.cbSize=sizeof(params);prop.blob.pBlobData=reinterpret_cast<BYTE*>(&params);
    }
    STDMETHODIMP ActivateCompleted(IActivateAudioInterfaceAsyncOperation* operation) override{
        ComPtr<IUnknown> unk;HRESULT activated=E_FAIL;
        result=operation->GetActivateResult(&activated,unk.GetAddressOf());
        if(SUCCEEDED(result))result=activated;
        if(SUCCEEDED(result))result=unk.As(&client);
        SetEvent(completed.h);
        return S_OK;
    }
};
static std::vector<int16_t> generated_signal(){
    std::vector<int16_t> result(static_cast<size_t>(render_frames)*2);
    uint32_t state=0x71e3u;int32_t left=0,right=0;
    for(UINT32 f=0;f<render_frames;++f){
        // Non-musical bounded PRNG plateaus; moderate synthetic amplitude,
        // intentionally different channels, no input files or microphones.
        if(f%64==0){state=state*1664525u+1013904223u;left=static_cast<int32_t>((state>>20)&2047)-1024;
            state=state*1664525u+1013904223u;right=static_cast<int32_t>((state>>20)&2047)-1024;}
        result[f*2]=static_cast<int16_t>(left*2);result[f*2+1]=static_cast<int16_t>(right*2);
    }
    return result;
}
static double correlate(const std::vector<int16_t>& expected,const std::vector<int16_t>& actual,size_t lag,size_t stride){
    constexpr size_t window=4096;
    double ab=0,aa=0,bb=0;
    if(actual.size()/2 < lag+window)return -2.;
    for(size_t i=0;i<window;i+=stride){
        for(size_t side=0;side<2;++side){
            double a=actual[(lag+i)*2+side],b=expected[i*2+side];
            ab+=a*b;aa+=a*a;bb+=b*b;
        }
    }
    return aa>0&&bb>0?ab/std::sqrt(aa*bb):-2.;
}
int wmain(int argc,wchar_t** argv){
    // Runtime opt-in only in intended disposable CI. This environment guard is
    // a safety contract (not an OS security sandbox); no arbitrary target PID.
    if(argc!=2||wcscmp(argv[1],L"--owned-audio-fixture")!=0||
       !env_exact(L"GITHUB_ACTIONS",L"true")||!env_exact(L"CUEFRAME_OWNED_WASAPI_TEST",L"1")){
        std::puts("{\"ok\":false,\"reason\":\"explicit_disposable_owned_fixture_required\"}");return 2;
    }
    try{
        ComScope com;
        const auto expected=generated_signal();
        auto activation=Microsoft::WRL::Make<OwnActivation>();
        if(!activation)throw E_OUTOFMEMORY;
        ComPtr<IActivateAudioInterfaceAsyncOperation> operation;
        check(ActivateAudioInterfaceAsync(VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK,__uuidof(IAudioClient),&activation->prop,activation.Get(),operation.GetAddressOf()));
        if(WaitForSingleObject(activation->completed.h,5000)!=WAIT_OBJECT_0)throw HRESULT_FROM_WIN32(ERROR_TIMEOUT);
        check(activation->result);
        ComPtr<IAudioClient> capture=activation->client;
        WAVEFORMATEX format=pcm_format();
        Handle capture_event{CreateEventW(nullptr,FALSE,FALSE,nullptr)};
        check(capture->Initialize(AUDCLNT_SHAREMODE_SHARED,AUDCLNT_STREAMFLAGS_LOOPBACK|AUDCLNT_STREAMFLAGS_EVENTCALLBACK|AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,0,0,&format,nullptr));
        check(capture->SetEventHandle(capture_event.h));
        ComPtr<IAudioCaptureClient> reader;
        check(capture->GetService(IID_PPV_ARGS(reader.GetAddressOf())));
        // Only default render endpoint for our generated output; never
        // enumerate recording endpoints and never activate endpoint loopback.
        ComPtr<IMMDeviceEnumerator> enumerator;
        check(CoCreateInstance(__uuidof(MMDeviceEnumerator),nullptr,CLSCTX_ALL,IID_PPV_ARGS(enumerator.GetAddressOf())));
        ComPtr<IMMDevice> endpoint;
        check(enumerator->GetDefaultAudioEndpoint(eRender,eConsole,endpoint.GetAddressOf()));
        ComPtr<IAudioClient> render;
        check(endpoint->Activate(__uuidof(IAudioClient),CLSCTX_ALL,nullptr,reinterpret_cast<void**>(render.GetAddressOf())));
        check(render->Initialize(AUDCLNT_SHAREMODE_SHARED,AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM|AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY,0,0,&format,nullptr));
        ComPtr<IAudioRenderClient> writer;
        check(render->GetService(IID_PPV_ARGS(writer.GetAddressOf())));
        UINT32 render_buffer=0;check(render->GetBufferSize(&render_buffer));
        if(render_buffer==0||render_buffer>rate)throw E_INVALIDARG;
        ClientStop recording{capture.Get()},playing{render.Get()};
        recording.start();
        UINT32 rendered=0;auto fill=[&](){
            UINT32 padding=0;check(render->GetCurrentPadding(&padding));
            if(padding>render_buffer)throw E_UNEXPECTED;
            UINT32 n=std::min(render_buffer-padding,render_frames-rendered);
            if(n){BYTE* ptr=nullptr;check(writer->GetBuffer(n,&ptr));
                if(!ptr){writer->ReleaseBuffer(n,AUDCLNT_BUFFERFLAGS_SILENT);throw E_POINTER;}
                memcpy(ptr,expected.data()+static_cast<size_t>(rendered)*2,static_cast<size_t>(n)*4);
                check(writer->ReleaseBuffer(n,0));rendered+=n;}
            return padding;
        };
        fill();playing.start();
        std::vector<int16_t> captured;captured.reserve(static_cast<size_t>(capture_cap)*2);
        UINT32 packet_count=0,silent_frames=0,discontinuities=0,timestamp_errors=0,position_gaps=0,backward_qpc=0;
        UINT64 last_qpc=0,next_position=0,first_position=0,first_qpc=0;bool initialized=false;
        struct PacketMeta{UINT64 sample_position,qpc_100ns;UINT32 frames;bool silent,discontinuity,timestamp_error;};
        std::vector<PacketMeta> metadata;metadata.reserve(512);
        const ULONGLONG deadline=GetTickCount64()+7000;ULONGLONG drain_until=0;
        while(GetTickCount64()<deadline){
            const UINT32 padding=fill();
            if(rendered==render_frames&&padding==0&&drain_until==0)drain_until=GetTickCount64()+250;
            WaitForSingleObject(capture_event.h,5);
            for(UINT32 iterations=0;iterations<128;++iterations){
                UINT32 available=0;check(reader->GetNextPacketSize(&available));if(!available)break;
                BYTE* data=nullptr;UINT32 frames=0;DWORD flags=0;UINT64 position=0,qpc=0;
                HRESULT hr=reader->GetBuffer(&data,&frames,&flags,&position,&qpc);
                if(hr==AUDCLNT_S_BUFFER_EMPTY)break;check(hr);
                CaptureGuard guard{reader.Get(),frames};
                if(!frames||frames>4096||position>std::numeric_limits<UINT64>::max()-frames||
                   frames>capture_cap-captured.size()/2)throw E_BOUNDS;
                if(flags&AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR)++timestamp_errors;
                if(initialized){
                    if(flags&AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY)++discontinuities;
                    if(position!=next_position)++position_gaps;
                    if(qpc<=last_qpc)++backward_qpc;
                }
                if(!initialized){first_position=position;first_qpc=qpc;}
                if(metadata.size()>=512||position<first_position||qpc<first_qpc)throw E_BOUNDS;
                metadata.push_back(PacketMeta{position-first_position,qpc-first_qpc,frames,
                    (flags&AUDCLNT_BUFFERFLAGS_SILENT)!=0,(flags&AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY)!=0,(flags&AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR)!=0});
                initialized=true;last_qpc=qpc;next_position=position+frames;
                if(flags&AUDCLNT_BUFFERFLAGS_SILENT){captured.insert(captured.end(),static_cast<size_t>(frames)*2,0);silent_frames+=frames;}
                else{
                    if(!data)throw E_POINTER;
                    const size_t old=captured.size();captured.resize(old+static_cast<size_t>(frames)*2);
                    memcpy(captured.data()+old,data,static_cast<size_t>(frames)*4);
                }
                ++packet_count;guard.release();
            }
            if(drain_until&&GetTickCount64()>=drain_until)break;
        }
        if(rendered!=render_frames||drain_until==0||captured.size()/2<4096||timestamp_errors||discontinuities||position_gaps||backward_qpc)throw E_FAIL;
        double best=-2.;size_t lag=0;
        for(size_t i=0;i+4096<=captured.size()/2;i+=16){double c=correlate(expected,captured,i,32);if(c>best){best=c;lag=i;}}
        best=-2.;size_t coarse=lag;
        for(size_t i=coarse>32?coarse-32:0;i<=coarse+32&&i+4096<=captured.size()/2;++i){double c=correlate(expected,captured,i,1);if(c>best){best=c;lag=i;}}
        if(best<.65)throw E_FAIL;
        // Only numerical provenance. No raw samples, windows, endpoints,
        // PIDs, paths or personal data written or printed.
        std::printf("{\"ok\":true,\"scope\":\"owned_process_synthetic_wasapi\",\"sample_rate\":%u,\"channels\":2,\"rendered_frames\":%u,\"captured_frames\":%zu,\"packets\":%u,\"silent_frames\":%u,\"later_discontinuities\":%u,\"timestamp_errors\":%u,\"position_gaps\":%u,\"backward_qpc\":%u,\"signal_correlation\":%.6f,\"signal_offset_frames\":%zu,\"packet_metadata\":[",rate,rendered,captured.size()/2,packet_count,silent_frames,discontinuities,timestamp_errors,position_gaps,backward_qpc,best,lag);
        for(size_t i=0;i<metadata.size();++i){
            const auto &m=metadata[i];
            std::printf("%s{\"sample_position\":%llu,\"qpc_100ns\":%llu,\"frames\":%u,\"silent\":%s,\"discontinuity\":%s,\"timestamp_error\":%s}",i?",":"",static_cast<unsigned long long>(m.sample_position),static_cast<unsigned long long>(m.qpc_100ns),m.frames,m.silent?"true":"false",m.discontinuity?"true":"false",m.timestamp_error?"true":"false");
        }
        std::puts("]}");
        return 0;
    }catch(HRESULT hr){
        std::printf("{\"ok\":false,\"scope\":\"owned_process_synthetic_wasapi\",\"hresult\":%lu}\n",static_cast<unsigned long>(hr));return 3;
    }catch(...){
        std::puts("{\"ok\":false,\"scope\":\"owned_process_synthetic_wasapi\",\"reason\":\"fixture_exception\"}");return 3;
    }
}
