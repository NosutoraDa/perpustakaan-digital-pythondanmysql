"""
uji_penjadwal.py - Menguji penjadwal pengembalian otomatis pada app.py (BR-12).

Cara pakai (MySQL/MariaDB aktif, sefolder dengan app.py dan database.py,
komputer punya layar karena Tkinter membuat jendela; jendela disembunyikan):
    python uji_penjadwal.py
Berjalan sekitar 5 detik.

Yang diuji:
  1. schedule_loan_expiration() tanpa argumen menghitung jeda sampai tengah malam berikutnya.
  2. Rantai asli penjadwal -> ELibraryApp.expire_due_loans -> database.expire_overdue_loans
     benar-benar mengubah pinjaman yang tenggatnya sudah tercapai menjadi 'Kembali'.
  3. Setelah berjalan, penjadwal memasang pengecekan berikutnya.

Batas: jeda dipersingkat menjadi 1,5 detik agar tidak menunggu tengah malam sungguhan.
Perilaku saat jam komputer benar-benar melewati 00.00 (atau komputer tidur) tidak diuji.
Memakai satu buku sementara yang dihapus di akhir.
"""
import sys
from datetime import date, datetime, time, timedelta

import database
from app import ELibraryApp

NIM_SISWA = "2026002"  # User 1
JUDUL = "ZZ_UJI_PENJADWAL"
JEDA_UJI_MS = 1500
TOLERANSI_MS = 5000

hasil = []


def cek(nama, kondisi, detail=""):
    hasil.append(bool(kondisi))
    status = "LULUS" if kondisi else "GAGAL"
    print(f"  [{status}] {nama}" + (f" -> {detail}" if detail else ""))


def q(sql, params=()):
    koneksi = database.connect_database()
    try:
        cur = koneksi.cursor()
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        koneksi.close()


def w(sql, params=()):
    koneksi = database.connect_database()
    try:
        cur = koneksi.cursor()
        cur.execute(sql, params)
        koneksi.commit()
        return cur.lastrowid
    finally:
        koneksi.close()


def hapus_data_uji():
    for (id_buku,) in q("SELECT id_buku FROM buku_digital WHERE judul_buku = %s", (JUDUL,)):
        w("DELETE FROM peminjaman WHERE id_buku = %s", (id_buku,))
        w("DELETE FROM buku_digital WHERE id_buku = %s", (id_buku,))


def status_pinjam(id_pinjam):
    return q("SELECT status FROM peminjaman WHERE id_pinjam = %s", (id_pinjam,))[0][0]


def main():
    r = q("SELECT id_pengguna FROM pengguna WHERE no_identitas = %s", (NIM_SISWA,))
    if not r:
        sys.exit(f"Pengguna NIM {NIM_SISWA} tidak ditemukan.")
    id_siswa = r[0][0]

    hari_ini = date.today()
    hapus_data_uji()
    app = None
    try:
        id_buku = w(
            "INSERT INTO buku_digital (judul_buku, penulis, penerbit, tgl_diunggah, jumlah_stok) "
            "VALUES (%s, 'Uji', 'Uji', %s, 1)",
            (JUDUL, hari_ini),
        )
        id_pinjam = w(
            "INSERT INTO peminjaman (id_pengguna, id_buku, tenggat_waktu, status) "
            "VALUES (%s, %s, %s, 'Aktif')",
            (id_siswa, id_buku, hari_ini),  # tenggat = hari ini, sudah harus dikembalikan
        )
        print(f"Tanggal uji: {hari_ini}; pinjaman uji id={id_pinjam} (tenggat hari ini, status 'Aktif')")

        app = ELibraryApp()
        app.withdraw()
        app.update()
        app.after_cancel(app.loan_expiration_after)  # timer tengah malam dari konstruktor

        # ---- 1. Perhitungan jeda sampai tengah malam ----
        print("\n1. Jeda penjadwalan tanpa argumen")
        terekam = []
        after_asli = app.after

        def after_rekam(ms, fungsi=None, *args):
            terekam.append(ms)
            return after_asli(ms, fungsi, *args)

        app.after = after_rekam
        app.schedule_loan_expiration()
        app.after_cancel(app.loan_expiration_after)
        del app.after  # kembalikan metode asli
        tengah_malam = datetime.combine(hari_ini + timedelta(days=1), time.min)
        harapan_ms = (tengah_malam - datetime.now()).total_seconds() * 1000
        cek(
            "jeda = waktu sampai 00.00 berikutnya (toleransi 5 detik)",
            terekam and abs(terekam[-1] - harapan_ms) < TOLERANSI_MS,
            f"jeda={terekam[-1] / 3600000:.2f} jam, harapan={harapan_ms / 3600000:.2f} jam" if terekam else "after() tidak terpanggil",
        )

        # ---- 2. Rantai penjadwal -> database ----
        print(f"\n2. Penjadwal dipersingkat menjadi {JEDA_UJI_MS / 1000:.1f} detik")
        cek("sebelum penjadwal berjalan: status 'Aktif'", status_pinjam(id_pinjam) == "Aktif", status_pinjam(id_pinjam))
        app.schedule_loan_expiration(JEDA_UJI_MS)

        def periksa():
            try:
                cek("setelah penjadwal berjalan: status 'Kembali'", status_pinjam(id_pinjam) == "Kembali", status_pinjam(id_pinjam))
                cek("penjadwalan berikutnya sudah terpasang", app.loan_expiration_after is not None)
            finally:
                if app.loan_expiration_after is not None:
                    app.after_cancel(app.loan_expiration_after)
                app.destroy()

        app.after(JEDA_UJI_MS + 3000, periksa)
        app.mainloop()
        app = None
    finally:
        if app is not None:
            try:
                app.destroy()
            except Exception:  # noqa: BLE001
                pass
        hapus_data_uji()
        print("\nData uji (buku sementara dan baris peminjamannya) sudah dihapus.")

    lulus = sum(hasil)
    print(f"\nRingkasan: {lulus} dari {len(hasil)} pemeriksaan lulus.")
    sys.exit(0 if hasil and lulus == len(hasil) else 1)


if __name__ == "__main__":
    main()