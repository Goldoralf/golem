// SPDX-License-Identifier: GPL-3.0-or-later
// golem-setup.exe — le fichier à double-cliquer sous Windows (docs/installer.md §1 bis, 2026-12-01).
//
// Il ne fait QU'UNE chose : lancer provision/bootstrap.ps1, celui du TAG de la release qui le porte, embarqué dans
// l'exécutable à la construction (tools/build_setup_exe.py) — jamais un script téléchargé depuis `main`. C'est
// exactement la ligne `irm … | iex` du README, sans terminal : même vérifications (Python signé par la PSF, liste de
// fichiers de la release signée par la clé de release), mêmes écrans, rien d'administrateur avant l'UAC des écrans.
//
// NON SIGNÉ (décision du mainteneur, 2026-12-01) : SmartScreen avertit au premier lancement. Il le dit lui-même à
// l'écran. Pas de fenêtre cachée, pas de téléchargement à lui : une console visible qui montre ce que fait le script.
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

#include "bootstrap_ps1.h"   // GOLEM_TAG (L"v0.7.6", ou L"" hors release), BOOTSTRAP[], BOOTSTRAP_LEN, BOOTSTRAP_SHA256

static void wait_enter(void) {
    printf("\nPress Enter to close this window.");
    fflush(stdout);
    (void)getchar();
}

static int fail(const char *what) {
    printf("\nx %s (Windows error %lu).\n  Help: https://github.com/Goldoralf/golem#install\n", what, GetLastError());
    wait_enter();
    return 1;
}

int wmain(int argc, wchar_t **argv) {
    // --about : ce que porte ce fichier, sans rien lancer (la CI et la note de test Windows le lisent)
    if (argc > 1 && wcscmp(argv[1], L"--about") == 0) {
        printf("golem setup %ls\nbootstrap.ps1 %u bytes, sha256 %s\n", GOLEM_TAG[0] ? GOLEM_TAG : L"(dev)",
               (unsigned)BOOTSTRAP_LEN, BOOTSTRAP_SHA256);
        return 0;
    }
    SetConsoleTitleW(L"golem setup");
    printf("golem setup %ls\n\n", GOLEM_TAG[0] ? GOLEM_TAG : L"(development build)");
    printf("This file is not signed with a code-signing certificate: that is why Windows warned you.\n");
    printf("It runs golem's own install script (the one-line install of the README), then opens the\n");
    printf("golem installer in its own window. Nothing is installed before you approve it there.\n\n");

    wchar_t dir[MAX_PATH], path[MAX_PATH], ps[MAX_PATH], cmd[3 * MAX_PATH];
    DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", dir, MAX_PATH);
    if (n == 0 || n > MAX_PATH - 64) return fail("LOCALAPPDATA is not set");
    wcscat(dir, L"\\golem-installer");                      // le cache du bootstrap : le même dossier
    if (!CreateDirectoryW(dir, NULL) && GetLastError() != ERROR_ALREADY_EXISTS) return fail("cannot create the setup folder");
    swprintf(path, MAX_PATH, L"%ls\\setup-%ls.ps1", dir, GOLEM_TAG[0] ? GOLEM_TAG : L"dev");

    HANDLE h = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return fail("cannot write the install script");
    DWORD wrote = 0;
    BOOL okw = WriteFile(h, BOOTSTRAP, (DWORD)BOOTSTRAP_LEN, &wrote, NULL);
    CloseHandle(h);
    if (!okw || wrote != BOOTSTRAP_LEN) return fail("cannot write the install script");

    // la release de CE fichier, sauf si l'utilisateur en impose une (même variable que le bootstrap)
    if (GOLEM_TAG[0] && GetEnvironmentVariableW(L"GOLEM_REF", NULL, 0) == 0)
        SetEnvironmentVariableW(L"GOLEM_REF", GOLEM_TAG);

    // le PowerShell du système par son chemin, jamais celui que le PATH trouverait en premier
    UINT m = GetSystemDirectoryW(ps, MAX_PATH);
    if (m == 0 || m > MAX_PATH - 48) return fail("cannot find the system folder");
    wcscat(ps, L"\\WindowsPowerShell\\v1.0\\powershell.exe");
    // -ExecutionPolicy Bypass pour CE processus seulement : la politique par défaut d'un Windows de bureau (Restricted)
    // refuse tout script, y compris celui-ci ; la ligne `irm | iex` du README passe outre de la même façon
    swprintf(cmd, sizeof cmd / sizeof cmd[0], L"\"%ls\" -NoLogo -NoProfile -ExecutionPolicy Bypass -File \"%ls\"", ps, path);

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof si);
    si.cb = sizeof si;
    ZeroMemory(&pi, sizeof pi);
    if (!CreateProcessW(ps, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) return fail("cannot start PowerShell");
    WaitForSingleObject(pi.hProcess, INFINITE);
    DWORD rc = 1;
    GetExitCodeProcess(pi.hProcess, &rc);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    DeleteFileW(path);                                      // l'installateur graphique a copié ce qu'il lui faut

    if (rc != 0) {
        printf("\nx The setup stopped (code %lu): the lines above say why.\n"
               "  Help: https://github.com/Goldoralf/golem#install\n", rc);
        wait_enter();
        return (int)rc;
    }
    printf("\nThe golem installer is open in its own window. You can close this one.\n");
    Sleep(8000);
    return 0;
}
