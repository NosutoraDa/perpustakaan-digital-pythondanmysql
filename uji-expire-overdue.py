"""
uji_expire_overdue.py - Pengujian lengkap pengembalian otomatis (BR-12).

Cara pakai (MySQL/MariaDB di XAMPP harus aktif, berkas ini sefolder dengan database.py):
    python uji_expire_overdue.py

Skrip membuat DUA BUKU SEMENTARA (ZZ_UJI_EXPIRE_A dan _B) agar data buku asli tidak
tersentuh, lalu menghapus keduanya beserta baris peminjamannya di akhir (juga bila uji gagal).
Satu-satunya efek pada data asli: pengecekan awal menutup pinjaman asli yang memang sudah
lewat tenggat (sama seperti yang dilakukan aplikasi saat dijalankan).

Bagian yang diuji:
  1. expire_overdue_loans() langsung, dengan empat kondisi tenggat berbeda.
  2. update_loan() otomatis membebaskan kuota dari pinjaman yang sudah lewat tenggat.
  3. get_books() otomatis menutup pinjaman yang sudah lewat tenggat.
Tidak diuji: penjadwal tengah malam di app.py. Waktu disimulasikan dengan mengubah
tenggat_waktu lewat SQL, bukan dengan menunggu hari berganti.
"""
import sys
from datetime import date, timedelta

import database

NIM = {"u1": "2026002", "u2": "2026003", "u3": "2026004"}
JUDUL_A = "ZZ_UJI_EXPIRE_A"
JUDUL_B = "ZZ_UJI_EXPIRE_B"

hasil = []


def cek(nama, kondisi, detail=""):
    hasil.append(bool(kondisi))
    status = "LULUS" if kondisi else "GAGAL"
    print(f"  [{status}] {nama}" + (f" -> {detail}" if detail else ""))


def q(sql, params=()):
    """SELECT dengan koneksi baru (selalu melihat data terbaru)."""
    koneksi = database.connect_database()
    try:
        cur = koneksi.cursor()
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        koneksi.close()


def w(sql, params=()):
    """INSERT/UPDATE/DELETE dengan koneksi baru, langsung di-commit."""
    koneksi = database.connect_database()
    try:
        cur = koneksi.cursor()
        cur.execute(sql, params)
        koneksi.commit()
        return cur.lastrowid
    finally:
        koneksi.close()


def tambah_buku(judul, stok, hari_ini):
    return w(
        "INSERT INTO buku_digital (judul_buku, penulis, penerbit, tgl_diunggah, jumlah_stok) "
        "VALUES (%s, 'Uji', 'Uji', %s, %s)",
        (judul, hari_ini, stok),
    )


def tambah_pinjam(id_pengguna, id_buku, tenggat, status):
    return w(
        "INSERT INTO peminjaman (id_pengguna, id_buku, tenggat_waktu, status) "
        "VALUES (%s, %s, %s, %s)",
        (id_pengguna, id_buku, tenggat, status),
    )


def baris(id_pinjam):
    return q(
        "SELECT status, tenggat_waktu FROM peminjaman WHERE id_pinjam = %s",
        (id_pinjam,),
    )[0]


def jumlah_aktif(id_buku):
    return q(
        "SELECT COUNT(*) FROM peminjaman WHERE id_buku = %s AND status = 'Aktif'",
        (id_buku,),
    )[0][0]


def hapus_data_uji():
    for judul in (JUDUL_A, JUDUL_B):
        for (id_buku,) in q("SELECT id_buku FROM buku_digital WHERE judul_buku = %s", (judul,)):
            w("DELETE FROM peminjaman WHERE id_buku = %s", (id_buku,))
            w("DELETE FROM buku_digital WHERE id_buku = %s", (id_buku,))


def main():
    ids = {}
    for kunci, nim in NIM.items():
        r = q("SELECT id_pengguna FROM pengguna WHERE no_identitas = %s", (nim,))
        if not r:
            sys.exit(f"Pengguna NIM {nim} tidak ditemukan.")
        ids[kunci] = r[0][0]

    hari_ini = date.today()
    kemarin = hari_ini - timedelta(days=1)
    besok = hari_ini + timedelta(days=1)
    print(f"Tanggal uji: {hari_ini}")

    hapus_data_uji()  # sisa dari uji sebelumnya yang terhenti
    try:
        # ---------- Prasyarat ----------
        awal = database.expire_overdue_loans()
        print(f"Prasyarat: {awal} pinjaman asli yang sudah lewat tenggat ditutup lebih dulu.")

        # ---------- 1. expire_overdue_loans() langsung ----------
        print("\n1. expire_overdue_loans() dengan empat kondisi tenggat (buku A, stok 3)")
        buku_a = tambah_buku(JUDUL_A, 3, hari_ini)
        l1 = tambah_pinjam(ids["u1"], buku_a, kemarin, "Aktif")    # lewat tenggat
        l2 = tambah_pinjam(ids["u2"], buku_a, hari_ini, "Aktif")   # tepat tenggat (batas)
        l3 = tambah_pinjam(ids["u3"], buku_a, besok, "Aktif")      # belum tenggat
        l4 = tambah_pinjam(ids["u1"], buku_a, kemarin, "Kembali")  # sudah dikembalikan
        cek("sebelum dijalankan: 3 pinjaman aktif", jumlah_aktif(buku_a) == 3, str(jumlah_aktif(buku_a)))

        diubah = database.expire_overdue_loans()
        cek("tepat 2 baris diubah", diubah == 2, f"diubah={diubah}")
        cek("tenggat kemarin -> 'Kembali'", baris(l1)[0] == "Kembali", baris(l1)[0])
        cek("tenggat hari ini (batas '<=') -> 'Kembali'", baris(l2)[0] == "Kembali", baris(l2)[0])
        cek("tenggat besok tetap 'Aktif'", baris(l3)[0] == "Aktif", baris(l3)[0])
        cek("yang sudah 'Kembali' tidak berubah", baris(l4)[0] == "Kembali", baris(l4)[0])
        cek("tanggal tenggat tidak ikut berubah", baris(l3)[1] == besok, str(baris(l3)[1]))
        cek("sisa kuota buku A = 2 (stok 3, aktif 1)", 3 - jumlah_aktif(buku_a) == 2, f"aktif={jumlah_aktif(buku_a)}")

        ulang = database.expire_overdue_loans()
        cek("dijalankan ulang: 0 baris diubah (idempoten)", ulang == 0, f"diubah={ulang}")
        cek("dijalankan ulang: status tidak berubah", baris(l3)[0] == "Aktif" and baris(l1)[0] == "Kembali")

        # ---------- 2. update_loan() membebaskan kuota ----------
        print("\n2. update_loan() membebaskan kuota dari pinjaman lewat tenggat (buku B, stok 1)")
        buku_b = tambah_buku(JUDUL_B, 1, hari_ini)
        ok1, pesan1 = database.update_loan(ids["u1"], buku_b, "borrow", 1)
        cek("User 1 meminjam buku B (kuota habis)", ok1 is True and jumlah_aktif(buku_b) == 1, pesan1)

        ok2, pesan2 = database.update_loan(ids["u2"], buku_b, "borrow", 1)
        cek("User 2 ditolak saat kuota habis", ok2 is False and pesan2 == "Semua salinan buku ini sedang dipinjam.", pesan2)

        id_u1 = q(
            "SELECT id_pinjam FROM peminjaman WHERE id_pengguna = %s AND id_buku = %s AND status = 'Aktif'",
            (ids["u1"], buku_b),
        )[0][0]
        w("UPDATE peminjaman SET tenggat_waktu = %s WHERE id_pinjam = %s", (hari_ini, id_u1))

        ok3, pesan3 = database.update_loan(ids["u2"], buku_b, "borrow", 1)
        cek("setelah tenggat User 1 tercapai, User 2 berhasil meminjam", ok3 is True, pesan3)
        cek("pinjaman User 1 otomatis 'Kembali'", baris(id_u1)[0] == "Kembali", baris(id_u1)[0])
        cek("jumlah aktif buku B tetap 1 (tidak melebihi stok)", jumlah_aktif(buku_b) == 1, str(jumlah_aktif(buku_b)))

        # ---------- 3. get_books() ikut menutup pinjaman lewat tenggat ----------
        print("\n3. get_books() menutup pinjaman lewat tenggat saat katalog dimuat")
        l5 = tambah_pinjam(ids["u3"], buku_b, kemarin, "Aktif")
        cek("sebelum katalog dimuat: baris masih 'Aktif'", baris(l5)[0] == "Aktif", baris(l5)[0])
        database.get_books(ids["u2"])
        cek("setelah get_books(): baris menjadi 'Kembali'", baris(l5)[0] == "Kembali", baris(l5)[0])
        cek("pinjaman User 2 (tenggat besok) tetap 'Aktif'", jumlah_aktif(buku_b) == 1, str(jumlah_aktif(buku_b)))
    finally:
        hapus_data_uji()
        print("\nData uji (dua buku sementara dan baris peminjamannya) sudah dihapus.")

    lulus = sum(hasil)
    print(f"\nRingkasan: {lulus} dari {len(hasil)} pemeriksaan lulus.")
    sys.exit(0 if lulus == len(hasil) else 1)


if __name__ == "__main__":
    main()
