| run | files | MB/file | upload wall s | files/s | MB/s | API ms/req (mean) | worker s/photo (mean) | processing wall s | API CPU s/photo | worker CPU s/photo | API peak RSS MB | worker peak RSS MB | scratch peak MB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| classic-local-12mp-c2 | 20 | 4.69 | 1.635 | 12.231 | 57.411 | 50 | 0.68 | 14.017 | 0.092 | 0.624 | 141.6 | 247.4 | 13.4 |
| classic-s3-12mp-c2 | 20 | 4.69 | 16.385 | 1.221 | 5.729 | 1049 | 3.85 | 66.99 | 0.784 | 2.851 | 140.9 | 259.1 | 22.5 |
| classic-s3-12mp-c4 | 20 | 4.69 | 19.662 | 1.017 | 4.775 | 2520 | 3.99 | 69.326 | 1.007 | 2.899 | 139.7 | 260.7 | 40.4 |
| classic-s3-24mp-c2 | 10 | 8.37 | 348.03 | 0.029 | 0.24 | 67264 | 22.91 | 13.625 | 1.231 | 3.261 | 142.6 | 376.9 | 40.1 |
| direct-s3-12mp-c2-faces | 20 | 4.69 | 24.441 | 0.818 | 3.841 | 859 | 2.23 | 24.561 | 0.255 | 2.645 | 139.9 | 509.5 | 13.5 |
| direct-s3-12mp-c2 | 20 | 4.69 | 14.549 | 1.375 | 6.452 | 528 | 0.98 | 8.196 | 0.177 | 0.787 | 144.5 | 255.9 | 13.5 |
| direct-s3-12mp-c4 | 20 | 4.69 | 11.49 | 1.741 | 8.17 | 729 | 1.11 | 15.097 | 0.257 | 0.871 | 147.5 | 255.5 | 18.9 |
| direct-s3-24mp-c2 | 10 | 8.37 | 22.65 | 0.442 | 3.695 | 2240 | 3.17 | 18.745 | 0.455 | 1.952 | 139.3 | 384.0 | 24.0 |

## classic-local-12mp-c2 classic_upload
   authorize_event_db: mean 3.6 ms p95 7.2
   db: mean 20.2 ms p95 30.3
   db_rows_and_commit: mean 18.6 ms p95 24.3
   duplicate_check_db: mean 3.7 ms p95 6.1
   original_put: mean 3.4 ms p95 6.8
   quota_lock_db: mean 4.3 ms p95 6.8
   receive_and_scratch_write_incl_sha256: mean 16.7 ms p95 22.9
   sha256: mean 4.8 ms p95 7.8
   counters/rec {'db_statements': 7.0, 'scratch_bytes': 4693791.4}
   worker stages: {'db': 19.0, 'inspect_and_full_decode': 214.5, 'original_download': 26.7, 'preview_encode': 322.8, 'preview_store': 6.3, 'thumb_encode': 82.5, 'thumb_store': 7.1}
   client: {'post_seconds': 0.135}
   stored: {'original_bytes': 93875828, 'preview_bytes': 6040541, 'thumbnail_bytes': 222379, 'photo_count': 20}
## classic-s3-12mp-c2 classic_upload
   authorize_event_db: mean 21.3 ms p95 39.9
   db: mean 248.2 ms p95 620.0
   db_rows_and_commit: mean 85.7 ms p95 122.9
   duplicate_check_db: mean 21.3 ms p95 44.2
   original_put: mean 679.0 ms p95 1078.0
   quota_lock_db: mean 170.3 ms p95 511.7
   receive_and_scratch_write_incl_sha256: mean 71.0 ms p95 100.7
   sha256: mean 25.6 ms p95 40.0
   counters/rec {'db_statements': 7.0, 's3_HeadObject': 1.0, 's3_PutObject': 1.0, 's3_bytes_out': 4693791.4, 's3_requests': 2.0, 'scratch_bytes': 4693791.4}
   worker stages: {'db': 82.8, 'inspect_and_full_decode': 1074.0, 'original_download': 478.3, 'preview_encode': 1585.9, 'preview_store': 136.1, 'thumb_encode': 407.6, 'thumb_store': 89.0}
   client: {'post_seconds': 1.468}
   stored: {'original_bytes': 93875828, 'preview_bytes': 6040541, 'thumbnail_bytes': 222379, 'photo_count': 20}
## classic-s3-12mp-c4 classic_upload
   authorize_event_db: mean 25.3 ms p95 47.9
   db: mean 1675.9 ms p95 2936.1
   db_rows_and_commit: mean 85.0 ms p95 118.6
   duplicate_check_db: mean 20.6 ms p95 40.0
   original_put: mean 708.4 ms p95 1071.8
   quota_lock_db: mean 1596.9 ms p95 2827.1
   receive_and_scratch_write_incl_sha256: mean 83.4 ms p95 137.8
   sha256: mean 26.8 ms p95 36.9
   counters/rec {'db_statements': 7.0, 's3_HeadObject': 1.0, 's3_PutObject': 1.0, 's3_bytes_out': 4693791.4, 's3_requests': 2.0, 'scratch_bytes': 4693791.4}
   worker stages: {'db': 93.1, 'inspect_and_full_decode': 1053.1, 'original_download': 558.0, 'preview_encode': 1655.1, 'preview_store': 155.4, 'thumb_encode': 377.5, 'thumb_store': 94.2}
   client: {'post_seconds': 3.603}
   stored: {'original_bytes': 93875828, 'preview_bytes': 6040541, 'thumbnail_bytes': 222379, 'photo_count': 20}
## classic-s3-24mp-c2 classic_upload
   authorize_event_db: mean 324.8 ms p95 2014.1
   db: mean 33610.9 ms p95 168556.2
   db_rows_and_commit: mean 1108.6 ms p95 3652.6
   duplicate_check_db: mean 286.9 ms p95 1049.8
   original_put: mean 33315.0 ms p95 172580.1
   quota_lock_db: mean 32088.1 ms p95 165402.8
   receive_and_scratch_write_incl_sha256: mean 140.2 ms p95 218.0
   sha256: mean 51.9 ms p95 91.3
   counters/rec {'db_statements': 7.0, 's3_HeadObject': 1.0, 's3_PutObject': 1.0, 's3_bytes_out': 8369910.1, 's3_requests': 2.0, 'scratch_bytes': 8369910.1}
   worker stages: {'db': 1623.6, 'inspect_and_full_decode': 1473.1, 'original_download': 14778.9, 'preview_encode': 1943.2, 'preview_store': 1487.1, 'thumb_encode': 1328.7, 'thumb_store': 910.5}
   client: {'post_seconds': 69.128}
   stored: {'original_bytes': 83699101, 'preview_bytes': 1711676, 'thumbnail_bytes': 97764, 'photo_count': 10}
## direct-s3-12mp-c2-faces direct_finalize
   canonical_put: mean 300.1 ms p95 510.5
   claim_session_db: mean 28.7 ms p95 61.0
   db: mean 78.8 ms p95 153.6
   db_rows_and_commit: mean 75.0 ms p95 230.7
   duplicate_check_db: mean 15.0 ms p95 34.9
   inspect_headers_exif: mean 23.0 ms p95 65.1
   sha256: mean 5.6 ms p95 8.5
   staging_cleanup: mean 28.0 ms p95 44.3
   staging_read_and_scratch_write_incl_sha256: mean 362.6 ms p95 595.5
   staging_stat_or_complete: mean 15.8 ms p95 29.4
   counters/rec {'db_statements': 10.0, 's3_DeleteObject': 1.0, 's3_GetBucketVersioning': 0.1, 's3_GetObject': 1.0, 's3_HeadObject': 4.0, 's3_PutObject': 1.0, 's3_bytes_in': 4693791.4, 's3_bytes_out': 4693791.4, 's3_requests': 7.1, 'scratch_bytes': 4693791.4}
   worker stages: {'db': 64.2, 'inspect_and_full_decode': 345.2, 'original_download': 189.0, 'preview_encode': 541.2, 'preview_store': 48.9, 'thumb_encode': 127.0, 'thumb_store': 39.7}
   client: {'initiate_seconds': 0.161, 'transfer_to_storage_seconds': 1.318, 'complete_seconds': 0.92, 'total_seconds': 2.399}
   stored: {'original_bytes': 93875828, 'preview_bytes': 6040541, 'thumbnail_bytes': 222379, 'photo_count': 20}
## direct-s3-12mp-c2 direct_finalize
   canonical_put: mean 237.0 ms p95 360.2
   claim_session_db: mean 15.3 ms p95 19.3
   db: mean 40.8 ms p95 61.0
   db_rows_and_commit: mean 34.3 ms p95 47.0
   duplicate_check_db: mean 12.8 ms p95 24.8
   inspect_headers_exif: mean 17.3 ms p95 24.2
   sha256: mean 7.1 ms p95 8.2
   staging_cleanup: mean 18.4 ms p95 23.9
   staging_read_and_scratch_write_incl_sha256: mean 178.4 ms p95 339.4
   staging_stat_or_complete: mean 8.8 ms p95 12.4
   counters/rec {'db_statements': 10.0, 's3_DeleteObject': 1.0, 's3_GetBucketVersioning': 0.05, 's3_GetObject': 1.0, 's3_HeadObject': 4.0, 's3_PutObject': 1.0, 's3_bytes_in': 4693791.4, 's3_bytes_out': 4693791.4, 's3_requests': 7.05, 'scratch_bytes': 4693791.4}
   worker stages: {'db': 24.1, 'inspect_and_full_decode': 262.7, 'original_download': 104.3, 'preview_encode': 409.4, 'preview_store': 52.0, 'thumb_encode': 99.2, 'thumb_store': 31.7}
   client: {'initiate_seconds': 0.135, 'transfer_to_storage_seconds': 0.727, 'complete_seconds': 0.565, 'total_seconds': 1.427}
   stored: {'original_bytes': 93875828, 'preview_bytes': 6040541, 'thumbnail_bytes': 222379, 'photo_count': 20}
## direct-s3-12mp-c4 direct_finalize
   canonical_put: mean 313.3 ms p95 426.3
   claim_session_db: mean 22.2 ms p95 39.7
   db: mean 73.6 ms p95 112.4
   db_rows_and_commit: mean 64.2 ms p95 103.1
   duplicate_check_db: mean 19.9 ms p95 43.9
   inspect_headers_exif: mean 21.2 ms p95 25.6
   sha256: mean 9.5 ms p95 13.4
   staging_cleanup: mean 28.6 ms p95 62.8
   staging_read_and_scratch_write_incl_sha256: mean 233.5 ms p95 387.2
   staging_stat_or_complete: mean 15.2 ms p95 40.3
   counters/rec {'db_statements': 10.0, 's3_DeleteObject': 1.0, 's3_GetBucketVersioning': 0.05, 's3_GetObject': 1.0, 's3_HeadObject': 4.0, 's3_PutObject': 1.0, 's3_bytes_in': 4693791.4, 's3_bytes_out': 4693791.4, 's3_requests': 7.05, 'scratch_bytes': 4693791.4}
   worker stages: {'db': 25.6, 'inspect_and_full_decode': 282.8, 'original_download': 130.9, 'preview_encode': 470.0, 'preview_store': 44.3, 'thumb_encode': 108.0, 'thumb_store': 47.7}
   client: {'initiate_seconds': 0.309, 'transfer_to_storage_seconds': 1.064, 'complete_seconds': 0.798, 'total_seconds': 2.171}
   stored: {'original_bytes': 93875828, 'preview_bytes': 6040541, 'thumbnail_bytes': 222379, 'photo_count': 20}
## direct-s3-24mp-c2 direct_finalize
   canonical_put: mean 1151.7 ms p95 2544.9
   claim_session_db: mean 27.6 ms p95 47.9
   db: mean 112.7 ms p95 200.2
   db_rows_and_commit: mean 107.2 ms p95 230.6
   duplicate_check_db: mean 57.9 ms p95 145.0
   inspect_headers_exif: mean 51.2 ms p95 156.6
   sha256: mean 10.1 ms p95 11.5
   staging_cleanup: mean 42.8 ms p95 72.5
   staging_read_and_scratch_write_incl_sha256: mean 768.8 ms p95 1189.9
   staging_stat_or_complete: mean 19.9 ms p95 38.0
   counters/rec {'db_statements': 10.0, 's3_DeleteObject': 1.0, 's3_GetBucketVersioning': 0.2, 's3_GetObject': 1.0, 's3_HeadObject': 4.0, 's3_PutObject': 1.0, 's3_bytes_in': 8369910.1, 's3_bytes_out': 8369910.1, 's3_requests': 7.2, 'scratch_bytes': 8369910.1}
   worker stages: {'db': 60.8, 'inspect_and_full_decode': 927.1, 'original_download': 473.2, 'preview_encode': 1323.7, 'preview_store': 94.8, 'thumb_encode': 216.8, 'thumb_store': 52.9}
   client: {'initiate_seconds': 0.374, 'transfer_to_storage_seconds': 1.744, 'complete_seconds': 2.3, 'total_seconds': 4.418}
   stored: {'original_bytes': 83699101, 'preview_bytes': 1711676, 'thumbnail_bytes': 97764, 'photo_count': 10}
