# fighters-megamix-kr

Fighters Megamix (USA, Sega Saturn) 한글화·개조 프로젝트.

## 목표
1. 메뉴와 모든 그래픽 텍스트 한글화 (타이틀 로고 등 디자인 요소 제외)
2. 저해상도로 그려지는 캐릭터·배경을 새턴 최고 해상도로 렌더링
3. 처음부터 전 캐릭터 해금, 게임 중 일시정지에서 커맨드 리스트 표시
4. 해상도가 지나치게 낮은 텍스처를 이미지 생성으로 재제작해 반영
5. 대상 런타임: RetroArch Beetle Saturn (mednafen_saturn) 코어

## 저장소 정책
- 원본 디스크 이미지·BIOS·추출한 원본 파일·원본에서 파생된 이미지는 커밋하지 않는다.
- 이 저장소에는 도구·번역 텍스트·자체 제작 폰트·빌드 스크립트만 둔다.
- 사용자는 자신의 디스크 이미지에 빌드 스크립트(또는 배포 패치)를 적용한다.

## 지원 입력
`docs/INPUT.md` 참고 (Redump 기준 Fighters Megamix (USA), 트랙 42개 BIN/CUE).

## 빌드 (개발자)
필요: Python 3.11+, `xdelta3`(패치 단계). 원본 디스크 폴더는 `rom/Fighters Megamix (USA)/` 또는 `--rom`/`FMM_ROM`.

```sh
python3 tools/disc/verify_source.py                 # 원본 43파일 sha256 확인
python3 build.py                                     # patches/release.txt 에 적힌 구성요소 → out/disc/ (Track 01 + cue + 오디오 링크, build.json)
python3 build.py --components                        # 변경 0 빌드 (결과 = 원본)
python3 tools/patch/make_patch.py                    # out/patch/fighters-megamix-kr.xdelta + .json, literal 구간 검사
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests        # 합성 데이터 단위 테스트 (capstone 필요)
```

- 모든 변경은 `patches/<구성요소>/writes.toml` 의 Expected Write(`writer, file, offset, expect_sha256, data`)로만 넣는다. 원본 대조 불일치·쓰기 겹침·등록 안 된 변경이 있으면 빌드가 실패하고 산출물을 남기지 않는다.
- `FMM:<chunk>:<stream offset>` 쓰기(압축 스트림 내용 교체)는 `data/fmm_pointers.csv`·`data/fmm_limits.toml` 이 있어야 한다. 없으면 빌드가 실패한다.
- `make_patch.py` 는 자체 VCDIFF 인코더(`tools/patch/vcdiff.py`, 표준 `xdelta3` 로 적용)로 안 바뀐 바이트와 원본 어딘가에 있는 8바이트 이상 문자열을 모두 COPY 로 적는다. 완성된 패치를 `xdelta3` 로 다시 읽어, literal(ADD/RUN)이 등록된 쓰기 범위·그 섹터의 EDC/ECC 밖에 있거나 원본에 있는 8바이트 문자열을 담고 있으면 실패한다.

## 패치 적용 (사용자)
필요: Python 3, `xdelta3`, Redump 기준 원본 디스크(`docs/INPUT.md`). Release 에서 `fighters-megamix-kr.xdelta`, `fighters-megamix-kr.json`, `apply_patch.py` 를 같은 폴더에 받는다.

```sh
python3 apply_patch.py --rom <"Fighters Megamix (USA)" 폴더를 담은 폴더> --patch fighters-megamix-kr.xdelta --out <결과 폴더>
```

적용 전에 원본 Track 01 sha256 을, 적용 후에 결과 sha256 을 확인한다. 하나라도 다르면 실패하고 결과를 남기지 않는다. 결과 폴더의 `Fighters Megamix (USA).cue` 를 RetroArch Beetle Saturn 으로 연다.
