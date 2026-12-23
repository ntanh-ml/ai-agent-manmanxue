# 分揀線故障手冊（教學用，自行編寫；模擬設備 Sim_Sorter_01）

## 00 正常基準與判斷原則
- 每箱擋住檢測門光電的時間 gate_block_ms ≈ 300 ÷ 輸送帶速度（m/s）。例：0.25 m/s 約 1200 ms，0.20 m/s 約 1500 ms，0.30 m/s 約 1000 ms。誤差 5% 以內算正常。
- 推桿行程時間 push_a_ms、push_b_ms 約 400 ms，350–450 ms 算正常。
- 相機平均灰階 cam_gray 約 150，135–165 算正常。
- 走到尾端的箱子都應該是剔除箱：end_count 的增加量和 count_reject 的增加量應該相同。
- 檢測門數量 gate_count 的增加量 ≈ count_a ＋ count_b ＋ end_count 的增加量，差距在 6 箱以內（線上還有箱子在走）。
- 編碼器每秒增加的脈波 ≈ 輸送帶速度 ÷ 0.314 × 1000。例：0.25 m/s 約 796 脈波／秒。
- 改速度、暫停、緊急停止、上游沒有來料，都不是故障。暫停時如果剛好有箱子停在檢測門，gate_block_ms 會出現一次很大的值，這是正常的。
- 零星少一、兩筆資料是正常的。
- 觀察時間不到 30 秒，一律回報資料不足（insufficient_data）。
- 看得出異常，但用來分辨原因的訊號沒有接，回報資料不足（insufficient_data），並寫出缺哪個訊號。
- 看得出異常，所需訊號也都在，但和手冊裡每一種故障都對不上，回報其他（other）。
- 通用下一步：N1 維持觀察，不處理。N2 補接缺少的訊號或延長觀察時間。N3 請工程師到現場，逐一核對訊號和實際動作。

## 0A 徵兆對照表
看 overview 的 status（低、正常、高），由上往下，用第一個符合的。只有一段不正常、後面又恢復的，當作正常。
- window_status 是「不到 30 秒」 → insufficient_data，不管其他項目
- gate_on_ratio 後面幾段一直是 0 或一直是 1，而且 end_minus_reject 是高 → 看 01 sensor_stuck
- block_ratio 是高（擋光時間變長），輸送帶速度沒變 → 看 02 belt_slip
- push_a_ms 或 push_b_ms 只有一支是高，而且超過 550 → 看 03 pusher_slow
- missing_status 是「少 5% 以上」 → 看 04 packet_loss
- gate_minus_out 是高（檢測門算得比出口多）；同一箱被算兩次時，block_ratio 會是低 → 看 05 count_mismatch
- cam_gray 是低，而且低於 120 → 看 06 camera_dark
- end_minus_reject 是高，而 block_ratio、push_a_ms、push_b_ms 有一項沒有接 → insufficient_data，寫出缺哪個訊號
- end_minus_reject 是高，訊號都有接，上面六種都不像 → other
- 上面都沒有 → normal
- 注意：箱子沒推到時，end_minus_reject 會是高，gate_minus_out 會是低。這是 01、02、03 都會有的後果，不是原因；gate_minus_out 是低，不是 count_mismatch。

## 01 檢測門光電卡住 sensor_stuck
- 徵兆：gate_count 停止增加，但是 end_count 繼續增加，而且超過 count_reject。count_a、count_b 過一陣子也停止增加，fifo_len 降到 0。
- 兩種樣子：卡在 ON 時 gate_on_ratio 一直是 1；卡在 OFF 時 gate_on_ratio 一直是 0。
- 容易混淆：上游沒有來料時，gate_count 也會停，但 end_count 不會多出箱子。
- 需要的訊號：gate_count、gate_on_ratio、end_count。
- 下一步：S1 清潔光電鏡面，檢查有沒有異物擋住。S2 用手遮一下光電，看 PLC 輸入燈有沒有變化。

## 02 輸送帶打滑 belt_slip
- 徵兆：馬達、變頻器、編碼器都正常，但箱子走得比較慢，gate_block_ms 比 300 ÷ 速度長 7% 以上，而且不是只有一兩箱。
- 後果：打滑嚴重時，箱子還沒到推桿就推了，end_count 超過 count_reject。
- 容易混淆：操作員降低速度時 gate_block_ms 也會變長，但 belt_speed_mps 會一起變小；打滑時 belt_speed_mps 不變。
- 需要的訊號：gate_block_ms、belt_speed_mps。
- 下一步：B1 停機後檢查皮帶張力。B2 檢查滾筒表面有沒有油、水或磨損。

## 03 推桿動作變慢 pusher_slow
- 徵兆：push_a_ms 或 push_b_ms 其中一支明顯變長，超過 550 ms，另一支正常。
- 後果：很慢的時候，箱子已經走過頭，end_count 超過 count_reject。
- 需要的訊號：push_a_ms、push_b_ms。
- 下一步：P1 量氣壓，檢查調壓閥和過濾器。P2 檢查氣管有沒有漏氣、氣缸有沒有卡住。

## 04 資料封包遺失 packet_loss
- 徵兆：收到的資料筆數比時間長度少很多，seq 會跳號，少 5% 以上。收到的那些資料本身都正常，累計數字也接得上。
- 容易混淆：零星少一、兩筆不算。
- 需要的訊號：seq。
- 下一步：L1 檢查網路線、交換器和無線訊號。L2 看閘道器記錄，確認有沒有斷線補傳。

## 05 計數不一致 count_mismatch
- 徵兆：gate_count 的增加量明顯大於 count_a ＋ count_b ＋ end_count，差距超過 6 箱，而且越來越大。gate_block_ms 有時候只有 40–120 ms，表示同一箱被算了兩次。
- 推桿、尾端都正常，end_count 和 count_reject 一致。
- 需要的訊號：gate_count、count_a、count_b、end_count、gate_block_ms。
- 下一步：C1 加長輸入濾波時間，或在程式裡加最小間隔。C2 檢查光電固定座有沒有鬆動、振動。

## 06 相機燈光變暗 camera_dark
- 徵兆：cam_gray 降到 120 以下，而且不是只有一兩筆。太暗時認不出紅標，cam_red_count 幾乎不增加，該剔除的箱子會混進 A 道或 B 道。
- 需要的訊號：cam_gray。
- 下一步：K1 檢查光源亮度、電源和接頭。K2 清潔燈罩和鏡頭，再比對標準樣品的灰階。
