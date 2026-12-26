// Standalone source candidate for a genuine Windows SDK/MSVC runner. It can
// capture ONLY its own generated test window under explicit disposable CI
// guards. No arbitrary HWND/monitor/device, no desktop capture or raw pixels
// exported, no file/network effects. Not compiled or run on Linux.
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0A00
#endif
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <windows.graphics.capture.interop.h>
#include <windows.graphics.directx.direct3d11.interop.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Graphics.Capture.h>
#include <winrt/Windows.Graphics.DirectX.h>
#include <winrt/Windows.Graphics.DirectX.Direct3D11.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace gc=winrt::Windows::Graphics::Capture;
namespace dx=winrt::Windows::Graphics::DirectX;
namespace d3d=winrt::Windows::Graphics::DirectX::Direct3D11;
constexpr wchar_t FixtureClass[]=L"CueframeOwnedSyntheticWgcFixture";
constexpr COLORREF Colors[]={RGB(220,36,50),RGB(28,178,76),RGB(42,82,221),RGB(240,206,30),RGB(202,38,208),RGB(30,213,214)};
static unsigned PaintStep=0;
static LRESULT CALLBACK FixtureProc(HWND h,UINT msg,WPARAM w,LPARAM l){
    switch(msg){
    case WM_TIMER: ++PaintStep;InvalidateRect(h,nullptr,FALSE);return 0;
    case WM_PAINT:{PAINTSTRUCT ps{};HDC dc=BeginPaint(h,&ps);RECT r{};GetClientRect(h,&r);LONG mx=r.right/2,my=r.bottom/2;const RECT boxes[]={{0,0,mx,my},{mx,0,r.right,my},{0,my,mx,r.bottom},{mx,my,r.right,r.bottom},{mx-r.right/10,my-r.bottom/10,mx+r.right/10,my+r.bottom/10}};
     for(unsigned i=0;i<5;++i){HBRUSH b=CreateSolidBrush(Colors[i==4?4+(PaintStep%2):i]);if(b){FillRect(dc,&boxes[i],b);DeleteObject(b);}}EndPaint(h,&ps);return 0;}
    case WM_DESTROY:KillTimer(h,1);return 0;
    default:return DefWindowProcW(h,msg,w,l);
    }
}
static bool EnvTrue(const wchar_t* name,const wchar_t* expected){wchar_t value[16]{};DWORD n=GetEnvironmentVariableW(name,value,16);return n>0&&n<16&&std::wstring(value)==expected;}
static bool OwnFixture(HWND h){DWORD pid=0;wchar_t name[64]{};return h&&IsWindow(h)&&GetWindowThreadProcessId(h,&pid)&&pid==GetCurrentProcessId()&&GetClassNameW(h,name,64)>0&&std::wstring(name)==FixtureClass;}
struct WindowOwner{HWND hwnd{};~WindowOwner(){if(OwnFixture(hwnd))DestroyWindow(hwnd);}};
struct FrameOwner{gc::Direct3D11CaptureFrame frame{nullptr};std::atomic<bool>* failed{};~FrameOwner(){if(frame)try{frame.Close();}catch(...){if(failed)failed->store(true);}}};
struct MapOwner{ID3D11DeviceContext* context;ID3D11Texture2D* texture;~MapOwner(){if(context&&texture)context->Unmap(texture,0);}};
struct Record{uint64_t pts_ns{};std::array<uint64_t,6> colors{};};
struct CaptureState{
    std::mutex mutex;
    std::atomic<bool> accepting{true},closed{false},failed{false};
    winrt::com_ptr<ID3D11Device> device;
    winrt::com_ptr<ID3D11DeviceContext> context;
    winrt::com_ptr<ID3D11Texture2D> staging;
    int width{},height{};
    int64_t first_ticks=-1,last_ticks=-1;
    std::vector<Record> frames;
    unsigned ignored{},failure_code{};
};
struct ApartmentOwner{ApartmentOwner(){winrt::init_apartment(winrt::apartment_type::multi_threaded);}~ApartmentOwner(){winrt::uninit_apartment();}};
struct CaptureSessionOwner{
    std::shared_ptr<CaptureState> state;gc::GraphicsCaptureItem item{nullptr};
    gc::Direct3D11CaptureFramePool pool{nullptr};gc::GraphicsCaptureSession session{nullptr};
    winrt::event_token arrived{},closed{};bool has_arrived=false,has_closed=false;
    bool close() noexcept{
        bool success=true;state->accepting=false;
        if(has_arrived){try{pool.FrameArrived(arrived);}catch(...){success=false;}has_arrived=false;}
        if(has_closed){try{item.Closed(closed);}catch(...){success=false;}has_closed=false;}
        if(session){try{session.Close();}catch(...){success=false;}session=nullptr;}
        if(pool){try{pool.Close();}catch(...){success=false;}pool=nullptr;}
        return success;
    }
    ~CaptureSessionOwner(){close();}
};
static bool ColorNear(const uint8_t* p,COLORREF color){return std::abs(int(p[0])-int(GetBValue(color)))<=4&&std::abs(int(p[1])-int(GetGValue(color)))<=4&&std::abs(int(p[2])-int(GetRValue(color)))<=4;}
static void FrameArrived(const std::shared_ptr<CaptureState>& state,const gc::Direct3D11CaptureFramePool& sender){
    if(!state->accepting.load())return;
    std::unique_lock<std::mutex> guard(state->mutex);
    if(!state->accepting.load()||state->frames.size()>=12)return;
    try{
        FrameOwner got{sender.TryGetNextFrame(),&state->failed};if(!got.frame){++state->ignored;return;}
        const auto size=got.frame.ContentSize();if(size.Width!=state->width||size.Height!=state->height){state->failed=true;state->failure_code=1;state->accepting=false;return;}
        const auto ticks=got.frame.SystemRelativeTime().count();if(ticks<0||ticks<=state->last_ticks){++state->ignored;return;}
        auto access=got.frame.Surface().as<::Windows::Graphics::DirectX::Direct3D11::IDirect3DDxgiInterfaceAccess>();
        winrt::com_ptr<ID3D11Texture2D> texture;winrt::check_hresult(access->GetInterface(__uuidof(ID3D11Texture2D),texture.put_void()));
        D3D11_TEXTURE2D_DESC desc{};texture->GetDesc(&desc);
        if(desc.Format!=DXGI_FORMAT_B8G8R8A8_UNORM||desc.MipLevels!=1||desc.ArraySize!=1||desc.SampleDesc.Count!=1||desc.Width!=UINT(state->width)||desc.Height!=UINT(state->height)){state->failed=true;state->failure_code=2;state->accepting=false;return;}
        if(!state->staging){desc.Usage=D3D11_USAGE_STAGING;desc.BindFlags=0;desc.CPUAccessFlags=D3D11_CPU_ACCESS_READ;desc.MiscFlags=0;winrt::check_hresult(state->device->CreateTexture2D(&desc,nullptr,state->staging.put()));}
        state->context->CopyResource(state->staging.get(),texture.get());D3D11_MAPPED_SUBRESOURCE map{};winrt::check_hresult(state->context->Map(state->staging.get(),0,D3D11_MAP_READ,0,&map));MapOwner mapped{state->context.get(),state->staging.get()};
        if(!map.pData||map.RowPitch<UINT(state->width)*4||map.RowPitch>UINT(state->width)*4+65536){state->failed=true;state->failure_code=3;state->accepting=false;return;}
        Record rec{};if(state->first_ticks<0)state->first_ticks=ticks;const auto rel=ticks-state->first_ticks;if(rel<0||uint64_t(rel)>UINT64_MAX/100){state->failed=true;state->failure_code=4;state->accepting=false;return;}rec.pts_ns=uint64_t(rel)*100;
        for(int y=0;y<state->height;++y){const auto* row=static_cast<const uint8_t*>(map.pData)+size_t(y)*map.RowPitch;for(int x=0;x<state->width;++x){const uint8_t* pixel=row+x*4;for(size_t c=0;c<6;++c)if(ColorNear(pixel,Colors[c])){++rec.colors[c];break;}}}
        // Prove content is the generated chart, before retaining any receipt.
        const uint64_t pixels=uint64_t(state->width)*uint64_t(state->height);uint64_t count=0;for(unsigned c=0;c<4;++c)count+=rec.colors[c];if(count<pixels/2||std::any_of(rec.colors.begin(),rec.colors.begin()+4,[&](uint64_t n){return n<pixels/20;})){++state->ignored;return;}
        state->last_ticks=ticks;state->frames.push_back(rec);if(state->frames.size()>=12)state->accepting=false;
    }catch(const winrt::hresult_error&){state->failed=true;state->failure_code=10;state->accepting=false;}catch(...){state->failed=true;state->failure_code=11;state->accepting=false;}
}
static void Pump(){MSG msg{};while(PeekMessageW(&msg,nullptr,0,0,PM_REMOVE)){TranslateMessage(&msg);DispatchMessageW(&msg);}std::this_thread::sleep_for(std::chrono::milliseconds(8));}
static int Fail(const char* reason){std::cout<<"{\"ok\":false,\"scope\":\"owned_synthetic_wgc_only\",\"reason\":\""<<reason<<"\"}\n";return 2;}
int wmain(int argc,wchar_t** argv){
    // No external source selector exists. Explicit disposable CI only; this
    // executable must not be used to capture a person's real desktop.
    if(argc!=2||std::wstring(argv[1])!=L"--owned-fixture"||!EnvTrue(L"GITHUB_ACTIONS",L"true")||!EnvTrue(L"CUEFRAME_OWNED_WGC_TEST",L"1"))return Fail("explicit_disposable_fixture_required");
    try{
        ApartmentOwner apartment;
        if(!gc::GraphicsCaptureSession::IsSupported())return Fail("wgc_unsupported");
        SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        WNDCLASSW wc{};wc.lpfnWndProc=FixtureProc;wc.hInstance=GetModuleHandleW(nullptr);wc.lpszClassName=FixtureClass;wc.hCursor=LoadCursorW(nullptr,IDC_ARROW);if(!RegisterClassW(&wc))return Fail("fixture_class_failed");
        WindowOwner window{CreateWindowExW(0,FixtureClass,L"Cueframe synthetic test chart",WS_OVERLAPPEDWINDOW,CW_USEDEFAULT,CW_USEDEFAULT,660,420,nullptr,nullptr,wc.hInstance,nullptr)};
        if(!OwnFixture(window.hwnd))return Fail("owned_fixture_identity_failed");ShowWindow(window.hwnd,SW_SHOW);UpdateWindow(window.hwnd);if(!SetTimer(window.hwnd,1,60,nullptr))return Fail("fixture_timer_failed");
        auto state=std::make_shared<CaptureState>();D3D_FEATURE_LEVEL feature{};bool warp=false;
        HRESULT hr=D3D11CreateDevice(nullptr,D3D_DRIVER_TYPE_HARDWARE,nullptr,D3D11_CREATE_DEVICE_BGRA_SUPPORT,nullptr,0,D3D11_SDK_VERSION,state->device.put(),&feature,state->context.put());
        if(FAILED(hr)){warp=true;state->device=nullptr;state->context=nullptr;hr=D3D11CreateDevice(nullptr,D3D_DRIVER_TYPE_WARP,nullptr,D3D11_CREATE_DEVICE_BGRA_SUPPORT,nullptr,0,D3D11_SDK_VERSION,state->device.put(),&feature,state->context.put());}
        if(FAILED(hr))return Fail("d3d11_unavailable");
        auto dxgi=state->device.as<IDXGIDevice>();winrt::com_ptr<::IInspectable> inspectable;winrt::check_hresult(CreateDirect3D11DeviceFromDXGIDevice(dxgi.get(),inspectable.put()));auto device=inspectable.as<d3d::IDirect3DDevice>();
        gc::GraphicsCaptureItem item{nullptr};auto factory=winrt::get_activation_factory<gc::GraphicsCaptureItem,IGraphicsCaptureItemInterop>();
        if(!OwnFixture(window.hwnd))return Fail("owned_fixture_identity_changed");winrt::check_hresult(factory->CreateForWindow(window.hwnd,winrt::guid_of<gc::GraphicsCaptureItem>(),winrt::put_abi(item)));
        auto size=item.Size();state->width=size.Width;state->height=size.Height;
        if(size.Width<320||size.Height<240||size.Width>1920||size.Height>1080)return Fail("fixture_dimensions_refused");
        CaptureSessionOwner owned{state};owned.item=item;
        owned.pool=gc::Direct3D11CaptureFramePool::CreateFreeThreaded(device,dx::DirectXPixelFormat::B8G8R8A8UIntNormalized,2,size);owned.session=owned.pool.CreateCaptureSession(item);
        owned.closed=item.Closed([state](auto const&,auto const&){state->closed=true;state->accepting=false;});owned.has_closed=true;
        owned.arrived=owned.pool.FrameArrived([state](auto const& sender,auto const&){FrameArrived(state,sender);});owned.has_arrived=true;
        owned.session.StartCapture();const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(10);
        while(state->accepting.load()&&std::chrono::steady_clock::now()<deadline&&OwnFixture(window.hwnd))Pump();
        state->accepting=false;
        // Source loss acceptance: close only our fixture, require WGC Closed,
        // never substitute a different window or wider display.
        if(OwnFixture(window.hwnd)){DestroyWindow(window.hwnd);window.hwnd=nullptr;}
        const auto close_deadline=std::chrono::steady_clock::now()+std::chrono::seconds(3);
        while(!state->closed.load()&&std::chrono::steady_clock::now()<close_deadline)Pump();
        if(!owned.close())return Fail("capture_resource_close_failed");
        std::lock_guard<std::mutex> lock(state->mutex);
        if(state->failed.load())return Fail("frame_acquisition_or_validation_failed");
        if(state->frames.size()!=12||!state->closed.load())return Fail("owned_capture_or_close_unverified");
        bool magenta=false,cyan=false;for(const auto& f:state->frames){magenta|=f.colors[4]>100;cyan|=f.colors[5]>100;}if(!magenta||!cyan)return Fail("synthetic_motion_unverified");
        std::cout<<"{\"ok\":true,\"scope\":\"owned_synthetic_wgc_only\",\"source_owned\":true,\"width\":"<<state->width<<",\"height\":"<<state->height<<",\"device_route\":\""<<(warp?"warp":"hardware_device_requested")<<"\",\"source_closed\":true,\"ignored\":"<<state->ignored<<",\"frames\":[";
        for(size_t i=0;i<state->frames.size();++i){if(i)std::cout<<',';const auto& f=state->frames[i];std::cout<<"{\"pts_ns\":"<<f.pts_ns<<",\"colors\":[";for(size_t j=0;j<6;++j){if(j)std::cout<<',';std::cout<<f.colors[j];}std::cout<<"]}";}std::cout<<"]}\n";return 0;
    }catch(const winrt::hresult_error&){return Fail("native_wgc_hresult_failure");}catch(...){return Fail("native_wgc_unknown_failure");}
}
