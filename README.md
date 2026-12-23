# fighters-megamix-kr

Fighters Megamix (USA, Sega Saturn) 한글화·개조 프로젝트. 대상은 RetroArch 의 Beetle Saturn(mednafen_saturn) 코어다.

## 목표와 현재 상태
| 목표 | 상태 |
|---|---|
| 메뉴와 그래픽 글자 한글화(로고·전투 연출 글자·스태프롤 제외, `docs/DECISIONS.md`) | 패치에 들어 있음 |
| 처음부터 전 캐릭터·숨은 항목 해금 | 패치에 들어 있음 |
| 일시정지에서 커맨드 리스트 표시 | 패치에 들어 있음(아래 조작) |
| 스태프롤이 리플레이에서 멈추는 원본 문제 수정 | 패치에 들어 있음 |
| 높은 해상도로 렌더링 | 이 패치에 없음. 해상도 배율이 있는 별도 에뮬레이터 코어로 해결한다 |
| 해상도가 낮은 텍스처 재제작 | 보류 |

완성된 패치는 [Releases](https://github.com/hada0127/fighters-megamix-kr/releases) 에서 받는다. 적용 방법은 아래 「패치 적용」.

## 커맨드 리스트 조작
대전 중 START 로 일시정지하고 메뉴 둘째 줄 「기술표 보기」를 고르면 일시정지한 플레이어의 기술표가 열린다. 닫으면 일시정지 메뉴로 돌아온다.

| 동작 | 새턴 버튼 | RetroArch(RetroPad) 버튼 |
|---|---|---|
| 일시정지 | START | START |
| 메뉴 줄 이동 | 방향키 상하 | 십자키 상하 |
| 메뉴 결정(기술표 보기에서는 기술표 열기) | A 또는 C | B 또는 R |
| 쪽 넘김 | 방향키 좌우 또는 상하 | 십자키 좌우 또는 상하 |
| 기술표 닫기(일시정지는 유지) | A, B, C, START | B, A, R, START |

코어의 기본 배치에서는 새턴 A·B·C 가 RetroPad B·A·R, 새턴 X·Y·Z 가 RetroPad Y·X·L 이다.

## 저장소 정책
- 원본 디스크 이미지·BIOS·추출한 원본 파일·원본에서 파생된 이미지는 커밋하지 않는다.
- 이 저장소에는 도구·번역 텍스트·자체 제작 폰트·빌드 스크립트만 둔다.
- 사용자는 자신의 디스크 이미지에 빌드 스크립트(또는 배포 패치)를 적용한다.

## 지원 입력
`docs/INPUT.md` 참고 (Redump 기준 Fighters Megamix (USA), 트랙 42개 BIN/CUE).

## 빌드 (개발자)
필요: Python 3.11+(venv 포함), `xdelta3`. 원본 디스크 폴더를 `rom/Fighters Megamix (USA)/` 에 두거나 `FMM_ROM`(그 상위 폴더)으로 알려 준다. 저장소 폴더에서 차례로 실행한다.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python tools/disc/verify_source.py         # 원본 43파일 sha256 확인
.venv/bin/python build.py                            # patches/release.txt 의 구성요소 → out/disc/ (Track 01, cue, 오디오 링크, build.json)
.venv/bin/python tools/patch/make_patch.py           # out/patch/fighters-megamix-kr.xdelta + .json, literal 구간 검사
.venv/bin/python tools/patch/apply_patch.py --patch out/patch/fighters-megamix-kr.xdelta   # 패치를 원본에 적용 → out/applied/ (43파일)
.venv/bin/python tools/disc/rebuild.py --verify "out/applied/Fighters Megamix (USA) (Track 01).bin"   # 모든 섹터의 EDC/ECC 확인
.venv/bin/python -m unittest discover -s tests       # 합성 데이터 단위 테스트
```

- 변경 0 빌드(결과 = 원본)로 도구를 확인하려면 출력 폴더를 따로 준다: `.venv/bin/python build.py --components --out out/empty`
- `build.py`·`make_patch.py`·`apply_patch.py` 는 원본 폴더를 출력으로 받지 않는다. 결과는 끝까지 성공했을 때만 한꺼번에 바뀌고, 실패하면 앞서 만든 결과가 그대로 남는다. 되돌리기까지 실패하면 이전 파일을 지우지 않고 그 위치를 알려준다.
- 모든 변경은 `patches/<구성요소>/writes.toml` 의 Expected Write(`writer, file, offset, expect_sha256, data`)로만 넣는다. 원본 대조 불일치·쓰기 겹침·등록 안 된 변경이 있으면 빌드가 실패한다.
- `FMM:<chunk>:<stream offset>` 쓰기(압축 스트림 내용 교체)는 `data/fmm_pointers.csv`·`data/fmm_limits.toml` 이 있어야 한다. 없으면 빌드가 실패한다.
- `make_patch.py` 는 자체 VCDIFF 인코더(`tools/patch/vcdiff.py`, 표준 `xdelta3` 로 적용)로 안 바뀐 바이트와 원본 어딘가에 있는 8바이트 이상 문자열을 모두 COPY 로 적는다. 완성된 패치를 `xdelta3` 로 다시 읽어, literal(ADD/RUN)이 등록된 쓰기 범위·그 섹터의 EDC/ECC 밖에 있거나 원본에 있는 8바이트 문자열을 담고 있거나 명령이 결과 전체를 덮지 않으면 실패한다.

## 패치 적용 (사용자)
필요: Python 3.8+, `xdelta3`, Redump 기준 원본 디스크 43파일(`docs/INPUT.md`). [Releases](https://github.com/hada0127/fighters-megamix-kr/releases) 에서 다음 네 파일을 같은 폴더에 받는다.

- `fighters-megamix-kr.xdelta`, `fighters-megamix-kr.json` (패치와 해시 목록, `out/patch/`)
- `apply_patch.py` (`tools/patch/`)
- `LICENSE` (`font/LICENSE`: 한글 글자에 쓴 Galmuri 폰트의 SIL Open Font License 1.1, Copyright © Lee Minseo)

```sh
python3 apply_patch.py --rom <"Fighters Megamix (USA)" 폴더를 담은 폴더> --patch fighters-megamix-kr.xdelta --out <결과 폴더>
```

적용 전에 원본 43파일의 sha256 을, 적용 후에 결과 Track 01 의 sha256 을 확인한다. 하나라도 없거나 다르면 실패하고, 결과 폴더에는 아무것도 더하지 않는다. 결과 폴더의 `Fighters Megamix (USA).cue` 를 RetroArch Beetle Saturn 으로 연다.

패치 파일은 표준 xdelta(VCDIFF) 형식이라 Track 01 에만 직접 적용해도 된다. 나온 파일로 원본의 Track 01 을 바꾸고 cue 와 나머지 트랙은 그대로 쓴다.

```sh
xdelta3 -d -s "Fighters Megamix (USA) (Track 01).bin" fighters-megamix-kr.xdelta "Track 01 (KR).bin"
```

패치 전에 만든 상태저장(savestate)은 불러오지 않는다. 영어판의 메모리가 그대로 돌아온다. 게임 안 세이브는 그대로 쓸 수 있다.
