<p align="center">
  <img src="assets/banner.svg" alt="Rush Duel Data Scraper" width="100%">
</p>

# Rush Duel Data Scraper

Scraper berbasis Python yang mengambil data kartu Yu-Gi-Oh! Rush Duel dari [Yugipedia](https://yugipedia.com), lalu merapikannya menjadi satu tabel dengan kolom yang konsisten: nomor kartu, nama, tipe, sub-tipe, ATK, DEF, dan teks efek. Hasilnya bisa langsung dibuka di LibreOffice, Excel, atau dipakai sebagai input untuk proyek lain seperti database kartu, aplikasi deck builder, atau analisis data.

Proyek ini lahir dari kebutuhan sederhana: data kartu Rush Duel tersebar di ribuan halaman wiki dengan format wikitext yang tidak seragam, dan menyalinnya manual jelas tidak masuk akal. Skrip ini mengotomatiskan seluruh prosesnya, mulai dari mengambil daftar kartu, mengunduh isi halaman, mengurai template, sampai menulis file akhir.

## Isi

- [Fitur](#fitur)
- [Tech stack dan skill](#tech-stack-dan-skill)
- [Cara kerja](#cara-kerja)
- [Instalasi](#instalasi)
- [Cara penggunaan](#cara-penggunaan)
- [Format output](#format-output)
- [Struktur proyek](#struktur-proyek)
- [Keputusan teknis](#keputusan-teknis)
- [Keterbatasan](#keterbatasan)
- [Etika penggunaan](#etika-penggunaan)

## Fitur

- **Pengambilan data lewat API resmi.** Skrip memakai MediaWiki API milik Yugipedia, bukan sekadar mengunduh HTML halaman, sehingga data yang didapat lebih bersih dan lebih stabil.
- **Fallback otomatis saat diblokir.** Koneksi dicoba berurutan: `requests` dengan User-Agent bot, `requests` dengan User-Agent browser, lalu `curl_cffi` yang meniru TLS Chrome. Cara pertama yang berhasil dipakai terus sampai selesai. Jika API tetap menolak, skrip beralih ke halaman HTML biasa.
- **Cache dan bisa dilanjutkan.** Wikitext setiap halaman disimpan ke `yugipedia_cache.json`. Kalau proses terputus di tengah jalan, menjalankannya lagi tidak mengulang dari awal.
- **Parser wikitext buatan sendiri.** Template `CardTable2` diurai tanpa library tambahan, termasuk template bersarang, tautan wiki, dan tag HTML.
- **Penyusunan efek yang rapi.** Teks efek disusun dengan label `[REQUIREMENT]`, `[EFFECT]`, `[CONTINUOUS EFFECT]`, dan `[MULTI-CHOICE EFFECT]`, plus bahan fusion bila ada, mengikuti format file contoh.
- **Banyak filter.** Bisa dibatasi per set (misalnya `RD/CA01`), per rentang Konami ID, per jumlah kartu untuk uji coba, atau per halaman daftar tertentu.
- **Tiga format output.** `.ods`, `.xlsx`, atau `.csv` (UTF-8 dengan BOM agar terbuka benar di Excel), dipilih dari ekstensi nama file.
- **Sopan terhadap server.** Ada jeda antar request yang bisa diatur, permintaan dikelompokkan per 50 judul, dan respons 429 ditangani dengan menunggu.
- **Deduplikasi dan pengurutan.** Satu nomor kartu hanya muncul sekali, dan hasil akhir diurutkan berdasarkan nomor kartu.

## Tech stack dan skill

| Area | Yang dipakai |
|---|---|
| Bahasa | Python 3 |
| HTTP | `requests`, `curl_cffi` (opsional, untuk meniru fingerprint TLS Chrome) |
| Parsing HTML | `BeautifulSoup4` |
| Pengolahan data | `pandas` |
| Format file | `odfpy` (ODS), `openpyxl` (XLSX), CSV |
| Antarmuka | `argparse` (CLI) |
| Sumber data | MediaWiki API Yugipedia |

Beberapa kemampuan yang terlihat dari proyek ini:

- **Web scraping yang tahan banting**: strategi fallback, retry dengan backoff, penanganan rate limit dan blokir.
- **Parsing teks tidak terstruktur**: membaca wikitext dengan template bersarang memakai pendekatan penghitung kedalaman kurung, tanpa regex tunggal yang rapuh.
- **Rekayasa data**: normalisasi, deduplikasi, dan pemetaan ke skema kolom yang tetap.
- **Desain CLI**: opsi yang jelas, nilai bawaan yang masuk akal, dan pesan error yang memberi arahan.
- **Ketahanan proses**: cache inkremental supaya pekerjaan panjang aman diinterupsi.

## Cara kerja

```
Halaman daftar Yugipedia
        |
        v
Daftar (Konami ID, judul halaman)
        |
        v
Unduh wikitext per batch 50 judul  --->  yugipedia_cache.json
        |
        v
Ekstrak template CardTable2  ->  parse field  ->  bersihkan wikitext
        |
        v
Susun baris per nomor kartu (filter set, filter ID)
        |
        v
DataFrame  ->  .ods / .xlsx / .csv
```

1. Skrip membaca halaman daftar kartu berdasarkan Konami index number, lalu mengumpulkan pasangan ID dan judul halaman.
2. Judul yang belum ada di cache diunduh per batch.
3. Dari wikitext, template `CardTable2` diambil dan field-nya diurai: tipe kartu, ATK, DEF, teks efek, dan daftar printing.
4. Setiap nomor printing (misalnya `RD/KP01-JP000`) menjadi satu baris. Monster dipecah menjadi tipe dan sub-tipe, sedangkan Spell dan Trap tidak punya ATK atau DEF.
5. Hasil diurutkan, dibersihkan dari duplikat, dan ditulis ke file.

## Instalasi

Dibutuhkan Python 3.8 atau lebih baru.

```bash
git clone https://github.com/<username>/yugioh_scrapper.git
cd yugioh_scrapper

pip install -r requirements.txt
```

`curl_cffi` bersifat opsional, tetapi disarankan jika Yugipedia memberi 403.

Secara opsional, cantumkan kontak Anda pada User-Agent bot (praktik yang dianjurkan untuk API MediaWiki):

```bash
export YUGIPEDIA_CONTACT="email-atau-url-repo-anda"
```

## Cara penggunaan

Uji cepat dengan 20 kartu:

```bash
python yugipedia_scraper.py --limit 20
```

Ambil satu set saja:

```bash
python yugipedia_scraper.py --set RD/CA01 -o DATA_YUGIPEDIA.ods
```

Ambil semua kartu dan semua printing (prosesnya lama, jadi biarkan cache bekerja):

```bash
python yugipedia_scraper.py -o semua.xlsx
```

Batasi berdasarkan Konami ID:

```bash
python yugipedia_scraper.py --id-min 15150 --id-max 15200
```

Pakai halaman daftar lain:

```bash
python yugipedia_scraper.py --list "List of Rush Duel cards by Konami index number/15000s"
```

### Opsi

| Opsi | Fungsi | Bawaan |
|---|---|---|
| `--list` | Satu atau lebih nama halaman daftar Yugipedia | Daftar Rush Duel berdasarkan Konami index number |
| `--set` | Hanya printing dengan prefiks nomor tertentu, misalnya `RD/CA01` | semua |
| `--id-min`, `--id-max` | Batas bawah dan atas Konami ID | tanpa batas |
| `--limit` | Batasi jumlah kartu, cocok untuk uji coba | tanpa batas |
| `-o`, `--output` | Nama file keluaran; ekstensi menentukan format | `DATA_YUGIPEDIA.ods` |
| `--cache` | Lokasi file cache wikitext | `yugipedia_cache.json` |
| `--delay` | Jeda antar request dalam detik | `1.0` |

### Jika koneksi diblokir

Yugipedia kadang memakai perlindungan yang menolak klien otomatis. Urutan yang disarankan: pasang `curl_cffi` lalu jalankan ulang, matikan VPN, atau coba dari jaringan lain. Naikkan `--delay` kalau sering mendapat respons 429.

## Format output

Setiap baris mewakili satu nomor kartu, dengan kolom berikut:

| Kolom | Isi |
|---|---|
| Card Number | Nomor printing, contoh `RD/5TH1-JP012` |
| Card Name | Nama kartu, diapit tanda kutip |
| Type | Tipe monster, contoh `Spellcaster` atau `Dragon` |
| Sub-Type 1 sampai 5 | Sub-tipe, contoh `Effect`, `Normal`, `Fusion` |
| ATK, DEF | Angka untuk monster, kosong untuk Spell dan Trap |
| EFFECT | Teks efek dengan label bagian |

Contoh baris dari `tes.xlsx`:

| Card Number | Card Name | Type | Sub-Type 1 | ATK | DEF | EFFECT |
|---|---|---|---|---|---|---|
| RD/5TH1-JP012 | "Sevens Road Magician" | Spellcaster | Effect | 2100 | 1500 | [REQUIREMENT] Send the top card of your Deck to the Graveyard.[EFFECT] This card gains ATK equal to [the number of different Attributes in your Graveyard] x 300, until the end of this turn. |

## Struktur proyek

```
yugioh_scrapper/
├── assets/
│   └── banner.svg              Banner README
├── yugipedia_scraper.py        Skrip utama (CLI)
├── requirements.txt            Daftar dependensi
├── .gitignore
├── yugipedia_cache.json        Cache wikitext hasil unduhan
├── DATA_YUGIPEDIA.ods          Contoh output: 50 kartu set RD/KP01
├── tes.xlsx                    Contoh output: 75 kartu set RD/5TH1
└── README.md
```

Dua file contoh di atas berguna sebagai acuan format. Cache juga sengaja disertakan, jadi skrip bisa dijalankan ulang untuk kartu yang sudah tersimpan tanpa menyentuh jaringan sama sekali.

## Keputusan teknis

- **Parser sendiri, bukan library wikitext.** Kebutuhannya sempit (satu jenis template), jadi parser kecil yang bisa dibaca dan diuji lebih masuk akal daripada menambah dependensi besar.
- **Pemisahan `|` berdasarkan kedalaman.** Field template bisa memuat `{{...}}` dan `[[...]]` yang berisi tanda `|` sendiri. Skrip menghitung kedalaman kurung supaya hanya pemisah tingkat atas yang dipotong.
- **Cache per judul halaman.** Dengan begitu menambah filter atau mengganti format output tidak memicu unduhan ulang.
- **Beberapa lapis koneksi.** Satu cara yang berhasil dipakai terus, jadi tidak ada percobaan berulang yang memperlambat proses.
- **Satu baris per printing.** Kartu yang sama bisa muncul di banyak set; memisahkannya per nomor kartu membuat data mudah dicocokkan dengan koleksi fisik.

## Keterbatasan

- Parser dibuat untuk template `CardTable2`. Halaman dengan struktur berbeda akan dilewati, dan skrip mencetak peringatan untuk kartu tanpa infobox atau printing.
- Format teks efek mengikuti file contoh, jadi tidak selalu identik dengan teks resmi di situs lain.
- Kekuatan fallback ke HTML biasa terbatas; blokir yang agresif tetap bisa menghentikan proses.
- Belum ada pengujian otomatis. Verifikasi saat ini dilakukan dengan membandingkan hasil terhadap file contoh.

## Etika penggunaan

Data kartu bersumber dari Yugipedia, yang kontennya dikelola komunitas dan tunduk pada lisensi situs tersebut. Yu-Gi-Oh! dan Rush Duel adalah merek dagang Konami. Proyek ini tidak berafiliasi dengan keduanya. Gunakan jeda request yang wajar, manfaatkan cache, dan pastikan pemakaian hasilnya sesuai ketentuan Yugipedia.
