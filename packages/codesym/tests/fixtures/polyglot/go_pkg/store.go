package storage

type Store struct {
	Path string
}

func (s *Store) Save(item string) bool {
	// OpenStore("ignore") in comment
	raw := `OpenStore("raw_backtick_ignore")`
	_ = raw
	return len(item) > 0
}

func OpenStore(path string) *Store {
	st := &Store{Path: path}
	st.Save("init")
	return st
}
