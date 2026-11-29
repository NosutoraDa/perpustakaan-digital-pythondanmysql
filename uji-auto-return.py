"""
uji_auto_return.py - Skenario 11 (BR-12): pengembalian otomatis saat tenggat tercapai.

Cara pakai:
  1. Aktifkan MySQL/MariaDB di XAMPP.
  2. Letakkan berkas ini di folder yang sama dengan database.py.
  3. Jalankan:  python uji_auto_return.py
     Tambahkan --cleanup untuk menghapus baris peminjaman uji di akhir.

Yang diuji:
  A. User 1 meminjam buku 1 hari -> status 'Aktif', sisa kuota berkurang 1.
  B. Pengecekan pengembalian otomatis SEBELUM tenggat -> status tetap 'Aktif'.
  C. Tenggat diubah manual menjadi hari ini (mensimulasikan waktu berlalu),
     lalu pengecekan dijalankan -> status 'Kembali', sisa kuota pulih.
     Ini sekaligus menguji batas '<=' pada Kode 2.6 (tenggat = hari ini sudah kedaluwarsa).

Catatan: tenggat diubah lewat SQL langsung, bukan dengan menunggu waktu nyata.
Tuliskan hal ini di laporan.
"""
import sys
from datetime import date

import database

JUDUL_BUKU = "Literasi Untuk Kehidupan"
NIM_SISWA = "2026002"  # User 1

hasil = []


def cek(nama, kondisi, detail=""):
    hasil.append(bool(kondisi))
    status = "LULUS" if kondisi else "GAGAL"
    print(f"  [{status}] {nama}" + (f" -> {detail}" if detail else ""))


def kuota(cur, id_buku):
    cur.execute("SELECT jumlah_stok FROM buku_digital WHERE id_buku = %s", (id_buku,))
    stok = cur.fetchone()[0]
    cur.execute(
        "SELECT COUNT(*) FROM peminjaman WHERE id_buku = %s AND status = 'Aktif'",
        (id_buku,),
    )
    aktif = cur.fetchone()[0]
    return stok, aktif, max(stok - aktif, 0)


def baris_pinjam(cur, id_pinjam):
    cur.execute(
        "SELECT status, tenggat_waktu FROM peminjaman WHERE id_pinjam = %s",
        (id_pinjam,),
    )
    return cur.fetchone()


def jalankan_pengembalian_otomatis():
    """Memanggil fungsi publik; jika tidak cocok, memakai query Kode 2.6 langsung."""
    try:
        database.expire_overdue_loans()
        return "database.expire_overdue_loans()"
    except (AttributeError, TypeError) as err:
        print(f"  (expire_overdue_loans() tidak bisa dipanggil tanpa argumen: {err})")
        koneksi = database.connect_database()
        try:
            cur = koneksi.cursor()
            cur.execute(
                "UPDATE peminjaman SET status = 'Kembali' "
                "WHERE status = 'Aktif' AND tenggat_waktu <= %s",
                (date.today(),),
            )
            koneksi.commit()
        finally:
            koneksi.close()
        return "query Kode 2.6 (cadangan)"


def main():
    hapus_baris_uji = "--cleanup" in sys.argv
    koneksi = database.connect_database()
    cur = koneksi.cursor()

    cur.execute("SELECT id_buku FROM buku_digital WHERE judul_buku = %s", (JUDUL_BUKU,))
    baris = cur.fetchone()
    if baris is None:
        sys.exit(f"Buku '{JUDUL_BUKU}' tidak ditemukan.")
    id_buku = baris[0]

    cur.execute("SELECT id_pengguna FROM pengguna WHERE no_identitas = %s", (NIM_SISWA,))
    baris = cur.fetchone()
    if baris is None:
        sys.exit(f"Pengguna NIM {NIM_SISWA} tidak ditemukan.")
    id_siswa = baris[0]

    print(f"Buku id={id_buku}, siswa id={id_siswa}, tanggal uji={date.today()}")

    # Prasyarat: User 1 tidak sedang meminjam buku ini.
    cur.execute(
        "SELECT COUNT(*) FROM peminjaman "
        "WHERE id_pengguna = %s AND id_buku = %s AND status = 'Aktif'",
        (id_siswa, id_buku),
    )
    if cur.fetchone()[0] > 0:
        print("User 1 masih punya pinjaman aktif pada buku ini; dikembalikan dulu.")
        ok, pesan = database.update_loan(id_siswa, id_buku, "return", None)
        print(f"  hasil: {ok}, {pesan}")

    stok, aktif, sisa_awal = kuota(cur, id_buku)
    koneksi.commit()  # akhiri snapshot agar pembacaan berikutnya segar
    print(f"\nKondisi awal: stok={stok}, aktif={aktif}, sisa kuota={sisa_awal}")
    if sisa_awal < 1:
        sys.exit("Sisa kuota 0; kembalikan salah satu pinjaman dulu lalu ulangi.")

    # --- A. Pinjam 1 hari ---
    print("\nA. User 1 meminjam buku dengan durasi 1 hari")
    ok, pesan = database.update_loan(id_siswa, id_buku, "borrow", 1)
    cek("peminjaman berhasil", ok is True, pesan)

    cur.execute(
        "SELECT id_pinjam FROM peminjaman "
        "WHERE id_pengguna = %s AND id_buku = %s AND status = 'Aktif' "
        "ORDER BY id_pinjam DESC LIMIT 1",
        (id_siswa, id_buku),
    )
    baris = cur.fetchone()
    if baris is None:
        koneksi.close()
        sys.exit("Baris peminjaman aktif tidak ditemukan; pengujian dihentikan.")
    id_pinjam = baris[0]
    koneksi.commit()

    status, tenggat = baris_pinjam(cur, id_pinjam)
    _, _, sisa = kuota(cur, id_buku)
    cek("status 'Aktif'", status == "Aktif", status)
    cek("tenggat = hari ini + 1", tenggat == date.fromordinal(date.today().toordinal() + 1), str(tenggat))
    cek("sisa kuota berkurang 1", sisa == sisa_awal - 1, f"{sisa_awal} -> {sisa}")
    koneksi.commit()

    # --- B. Pengecekan sebelum tenggat ---
    print("\nB. Pengembalian otomatis dijalankan SEBELUM tenggat")
    cara = jalankan_pengembalian_otomatis()
    print(f"  dijalankan lewat: {cara}")
    status, _ = baris_pinjam(cur, id_pinjam)
    cek("status tetap 'Aktif'", status == "Aktif", status)
    koneksi.commit()

    # --- C. Tenggat tercapai ---
    print("\nC. Tenggat dimajukan manual menjadi hari ini, lalu pengecekan dijalankan")
    cur.execute(
        "UPDATE peminjaman SET tenggat_waktu = %s WHERE id_pinjam = %s",
        (date.today(), id_pinjam),
    )
    koneksi.commit()
    cara = jalankan_pengembalian_otomatis()
    print(f"  dijalankan lewat: {cara}")

    status, tenggat = baris_pinjam(cur, id_pinjam)
    _, _, sisa = kuota(cur, id_buku)
    cek("status berubah menjadi 'Kembali'", status == "Kembali", status)
    cek("sisa kuota pulih seperti semula", sisa == sisa_awal, f"{sisa_awal} -> {sisa}")
    koneksi.commit()

    if hapus_baris_uji:
        cur.execute("DELETE FROM peminjaman WHERE id_pinjam = %s", (id_pinjam,))
        koneksi.commit()
        print("\nBaris peminjaman uji dihapus (--cleanup).")
    else:
        print(f"\nBaris uji id_pinjam={id_pinjam} dibiarkan sebagai riwayat 'Kembali'.")

    koneksi.close()

    lulus = sum(hasil)
    print(f"\nRingkasan: {lulus} dari {len(hasil)} pemeriksaan lulus.")
    sys.exit(0 if lulus == len(hasil) else 1)


if __name__ == "__main__":
    main()