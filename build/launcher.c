/* MnM Companion.exe: runs the app with the Python that sits beside it.
 *
 * Being its own program gives it a name and icon in Windows, and no console.
 * With arguments it behaves like python.exe, which the reading processes need.
 */
#define UNICODE
#include <windows.h>
#include <shellapi.h>

typedef int (*py_main)(int, wchar_t **);

static int fail(const wchar_t *what) {
    MessageBoxW(NULL, what, L"M&M Companion", MB_OK | MB_ICONERROR);
    return 1;
}

int WINAPI WinMain(HINSTANCE self, HINSTANCE previous, LPSTR line, int show) {
    static wchar_t folder[32768], path[32768];
    wchar_t *app[3], **args;
    int count;
    if (!GetModuleFileNameW(NULL, folder, 32000))
        return fail(L"N\u00E3o foi poss\u00EDvel abrir a app.");
    *wcsrchr(folder, L'\\') = 0;
    args = CommandLineToArgvW(GetCommandLineW(), &count);
    if (!args)
        return fail(L"N\u00E3o foi poss\u00EDvel abrir a app.");
    if (count == 1) {
        CreateMutexW(NULL, FALSE, L"MnMCompanionAberta");  /* the installer waits for this */
        SetCurrentDirectoryW(folder);
        wcscpy(path, folder);
        wcscat(path, L"\\app\\arranque.py");
        app[0] = args[0]; app[1] = path; app[2] = NULL;
        args = app;
        count = 2;
    }
    wcscat(folder, L"\\python312.dll");
    HMODULE python = LoadLibraryExW(folder, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    py_main run = python ? (py_main)(void *)GetProcAddress(python, "Py_Main") : NULL;
    if (!run)
        return fail(L"A instala\u00E7\u00E3o est\u00E1 incompleta. Volta a instalar; os teus dados n\u00E3o se perdem.");
    return run(count, args);
}
